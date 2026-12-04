import streamlit as st
import serial, serial.tools.list_ports
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import time, json
import threading
try:
    import winsound
except ImportError:
    winsound = None
from pathlib import Path
from datetime import datetime

st.set_page_config(page_title='Machine Health Monitor', page_icon='⚙️', layout='wide')
F=['X_RMS','Y_RMS','Z_RMS']
C=['Window','Samples','Actual_Hz','Errors']+[f'{a}_{b}' for a in 'XYZ' for b in ['RMS','Peak','P2P']]
P=Path(__file__).resolve().with_name('machine_profile_v3.json')
T=3.5
s=st.session_state
for k,v in dict(ser=None,buf=b'',rows=[],alerts=[],mode='IDLE',status='DISCONNECTED',off=[],cal=[],profile=None,skip=0,streak=0,running=0,valid=0,ignored=0,last=0.,message='',score=None,manual=False,declared='OFF',alarm_enabled=True).items():
    if k not in s: s[k]=v

if s.profile is None and P.exists():
    try:
        profile=json.loads(P.read_text(encoding='utf-8'))
        required={'manual','median','mad','scale','off_threshold','on_threshold','machine','windows'}
        if not required.issubset(profile):
            raise ValueError('saved profile is incomplete')
        s.profile=profile
        s.manual=bool(profile.get('manual',False))
        s.status='CALIBRATION LOADED'
    except (OSError,json.JSONDecodeError,ValueError) as e:
        s.message=f'Could not load saved calibration: {e}'

def play_alarm():
    if winsound is None:
        return
    for _ in range(3):
        try:
            winsound.Beep(1500, 500)
            time.sleep(0.2)
        except (AttributeError, RuntimeError, OSError):
            break

def trigger_alarm():
    threading.Thread(target=play_alarm, daemon=True).start()

def start(mode):
    s.mode=mode; s.cal=[]; s.skip=2; s.score=None; s.streak=0; s.running=0; s.message=''; s.status=mode
    if mode=='CALIBRATE OFF': s.off=[]; s.profile=None

def process(r):
    if time.monotonic()-s.last>10: s.streak=0; s.running=0
    s.valid+=1; s.last=time.monotonic()
    x=np.array([r[f] for f in F]); level=float(np.linalg.norm(x)); s.score=None
    if s.mode in ('CALIBRATE OFF','CALIBRATE ON') and s.manual and s.declared != ('OFF' if s.mode=='CALIBRATE OFF' else 'ON'):
        s.mode='IDLE'; s.status='CALIBRATION CANCELLED'; s.message='Motor state changed during calibration.'
    if s.skip: s.skip-=1
    elif s.mode in ('CALIBRATE OFF','CALIBRATE ON'):
        s.cal.append(x.tolist())
        if s.mode=='CALIBRATE OFF' and len(s.cal)>=10:
            s.off=s.cal.copy(); s.mode='WAIT ON'; s.status='OFF CALIBRATION COMPLETE'; s.message='Switch motor ON, wait 5 seconds, then calibrate healthy motor.'
        elif s.mode=='CALIBRATE ON' and len(s.cal)>=30:
            a=np.array(s.cal); off=np.linalg.norm(s.off,axis=1); on=np.linalg.norm(a,axis=1)
            lo=float(max(off)); hi=float(min(on))
            if hi<=1.5*lo and not s.manual:
                s.mode='IDLE'; s.status='CALIBRATION FAILED'; s.message=f'OFF maximum {lo:.5f} g; ON minimum {hi:.5f} g. Check motor and mounting; repeat calibration.'
            else:
                med=np.median(a,axis=0); mad=np.median(abs(a-med),axis=0)
                s.profile=dict(manual=s.manual,median=med.tolist(),mad=mad.tolist(),scale=np.maximum(1.4826*mad,.0001).tolist(),off_threshold=lo+.25*(hi-lo),on_threshold=lo+.6*(hi-lo),machine='Motor A',windows=30)
                P.write_text(json.dumps(s.profile,indent=2),encoding='utf-8'); s.mode='MONITOR'; s.status='STARTING'; s.message='Calibration saved. Monitoring active.'
    elif s.mode=='MONITOR' and s.profile:
        p=s.profile; prev=s.status
        if (s.declared=='OFF' if p.get('manual') else level<=p['off_threshold']):
            s.status='MOTOR OFF'; s.running=0; s.streak=0
        elif not p.get('manual') and not s.running and level<p['on_threshold']:
            s.status='TRANSITION'; s.streak=0
        else:
            s.running+=1
            if s.running<=2: s.status='STARTING'
            else:
                s.score=float(max(abs(x-np.array(p['median']))/np.array(p['scale'])))
                s.streak=s.streak+1 if s.score>T else 0
                s.status='ABNORMAL' if s.streak>=3 else 'CAUTION' if s.streak else 'NORMAL'
                if s.status=='ABNORMAL' and prev!='ABNORMAL':
                    s.alerts.append(dict(Time=datetime.now().isoformat(timespec='seconds'),Window=r['Window'],Score=s.score,Status='ABNORMAL'))
                    if s.alarm_enabled: trigger_alarm()
    s.rows.append(dict(Time=datetime.now().isoformat(timespec='milliseconds'),**r,Level=level,Score=s.score,Status=s.status))
    s.rows=s.rows[-2000:]

def poll():
    if s.ser is None: return
    try:
        s.buf+=s.ser.read(min(s.ser.in_waiting,65536))
        while b'\n' in s.buf:
            raw,s.buf=s.buf.split(b'\n',1); line=raw.decode(errors='replace').strip()
            if line.startswith('WINDOW ERROR'): s.ignored+=1; continue
            if line.startswith(('Window','MPU')) or not line: continue
            try:
                a=list(map(float,line.split(',')))
                if len(a)!=13 or not np.isfinite(a).all() or a[1]!=512 or a[3]!=0 or not 190<=a[2]<=210 or min(a[4:])<0: raise ValueError()
            except ValueError: s.ignored+=1; continue
            process(dict(zip(C,a)))
        if len(s.buf)>65536: s.buf=b''
    except Exception as e:
        try:
            s.ser.close()
        except (serial.SerialException, OSError):
            pass
        s.ser=None; s.mode='IDLE'; s.status='SENSOR ERROR'; s.message=str(e)

st.title('⚙️ Adaptive Machine Health Monitor')
st.caption('Live sensor measurements • Motor A • ESP32 + MPU6050')

@st.fragment(run_every=0.7)
def dashboard():
    poll()
    with st.expander('Device & calibration controls', expanded=True):
        ports=[p.device for p in serial.tools.list_ports.comports()]
        port=st.selectbox('Serial port',ports or ['No ports'],disabled=s.ser is not None)
        if st.button('Connect ESP32',disabled=s.ser is not None or not ports):
            try:
                s.ser=serial.Serial(port,115200,timeout=0); s.buf=b''; s.last=time.monotonic(); s.status='CONNECTED'; s.mode='IDLE'; s.message=''; s.rows=[]; s.score=None
            except (serial.SerialException, OSError) as e: s.message=str(e)
            st.rerun()
        if st.button('Disconnect',disabled=s.ser is None):
            try:
                s.ser.close()
            except (serial.SerialException, OSError) as e:
                s.message=str(e)
            s.ser=None; s.mode='IDLE'; s.status='DISCONNECTED'; s.score=None; st.rerun()
        busy=s.mode in ('CALIBRATE OFF','CALIBRATE ON')
        s.manual=st.checkbox('Manual motor state (if automatic separation fails)',value=s.manual,disabled=busy or s.mode=='MONITOR')
        if s.manual or (s.profile and s.profile.get('manual')):
            s.declared=st.radio('Actual motor state',['OFF','ON'],horizontal=True,index=int(s.declared=='ON'))
            st.caption('Set this to the physical motor state. Manual mode does not infer rotation.')
        if st.button('1. Calibrate Motor OFF',disabled=s.ser is None or busy or (s.manual and s.declared!='OFF')): start('CALIBRATE OFF'); st.rerun()
        if st.button('2. Calibrate Healthy Motor',disabled=s.ser is None or busy or len(s.off)<10 or (s.manual and s.declared!='ON')): start('CALIBRATE ON'); st.rerun()
        if st.button('Start Monitoring',disabled=s.ser is None or not s.profile or busy): start('MONITOR'); s.status='STARTING'; st.rerun()
        if st.button('Stop / Cancel',disabled=s.ser is None): s.mode='IDLE'; s.status='STOPPED'; s.score=None; s.streak=0; st.rerun()
        st.caption('Detection threshold: 3.5 · Alert confirmation: 3 valid windows')
    with st.expander('Audible alarm settings', expanded=True):
        s.alarm_enabled=st.checkbox('Enable laptop alarm', value=s.alarm_enabled)
        if st.button('Test alarm sound'): trigger_alarm()
    st.divider()
    st.caption('ESP32 vibration acquisition · MPU6050 sensor · Median–MAD analysis')
    stale=s.ser is not None and time.monotonic()-s.last>10
    status='NO VALID DATA' if stale else s.status
    if status=='ABNORMAL': st.error('🔴 ABNORMAL VIBRATION DETECTED — inspect machine')
    elif status=='NORMAL': st.success('🟢 MACHINE NORMAL')
    elif status=='CAUTION': st.warning('🟠 CAUTION — unusual vibration')
    elif status in ('CALIBRATION FAILED','SENSOR ERROR','NO VALID DATA'): st.error(status)
    else: st.info(status)
    if s.message: st.caption(s.message)
    if s.profile and s.profile.get('manual'): st.warning('Manual motor-state mode: confirm physical rotation before interpreting scores.')
    if not s.profile:
        st.caption('Waiting for a healthy-motor calibration before anomaly monitoring begins.')
    if busy:
        n=10 if s.mode=='CALIBRATE OFF' else 30
        st.progress(min(len(s.cal)/n,1),text=f'{s.mode}: {len(s.cal)}/{n} valid windows')
    r=s.rows[-1] if s.rows and s.ser is not None and not stale else None
    cols=st.columns(4)
    for col,f in zip(cols,F): col.metric(f.replace('_',' '),f'{r[f]:.5f} g' if r else '—')
    cols[3].metric('Anomaly score',f'{s.score:.2f}' if s.score is not None and r else '—')
    a,b,c=st.columns(3); a.metric('Valid windows',s.valid); b.metric('Ignored windows',s.ignored); c.metric('Abnormal streak',s.streak)
    if s.rows:
        df=pd.DataFrame(s.rows); d=df.tail(100).reset_index(drop=True)
        left,right=st.columns([2,1])
        with left:
            st.subheader('Live vibration trends')
            feature=st.radio('Feature',['RMS','Peak','P2P'],horizontal=True)
            fig=go.Figure()
            for axis,color in zip('XYZ',['#38bdf8','#fbbf24','#a78bfa']):
                fig.add_scatter(x=d.Time,y=d[f'{axis}_{feature}'],name=axis,mode='lines+markers',line=dict(color=color,width=2))
            fig.update_layout(height=330,yaxis_title='Acceleration (g)',margin=dict(l=10,r=10,t=15,b=10),legend_orientation='h',uirevision='vibration')
            st.plotly_chart(fig,use_container_width=True)
        with right:
            st.subheader('Anomaly score')
            if r and s.score is not None:
                fig=go.Figure(go.Indicator(mode='gauge+number',value=s.score,gauge=dict(axis=dict(range=[0,max(10,s.score*1.1)]),steps=[dict(range=[0,T],color='#166534'),dict(range=[T,max(10,s.score*1.1)],color='#991b1b')],threshold=dict(value=T,line=dict(color='orange',width=4)),bar=dict(color='#38bdf8'))))
                fig.update_layout(height=260,margin=dict(l=20,r=20,t=35,b=10)); st.plotly_chart(fig,use_container_width=True)
            else: st.info('Score available after successful calibration and running-state detection.')
        st.subheader('Anomaly score history')
        fig=go.Figure()
        fig.add_scatter(
            x=d.Time,
            y=d.Score,
            name='Anomaly score',
            mode='lines+markers',
            line=dict(color='#38bdf8',width=2)
        )
        fig.update_layout(
            height=260,
            margin=dict(l=10,r=10,t=20,b=10),
            yaxis_title='Anomaly score',
            xaxis_title='Time'
        )
        st.plotly_chart(fig,use_container_width=True)
        if s.profile and r:
            st.subheader('Healthy baseline vs current RMS')
            fig=go.Figure([go.Bar(name='Baseline',x=F,y=s.profile['median']),go.Bar(name='Current',x=F,y=[r[f] for f in F])]); fig.update_layout(barmode='group',height=280,yaxis_title='g'); st.plotly_chart(fig,use_container_width=True)
        with st.expander('Recent measurements'): st.dataframe(df.tail(20),use_container_width=True)
        st.download_button('Download session CSV',df.to_csv(index=False),'monitoring_log.csv','text/csv')
    else: st.info('Connect ESP32 to display live graphs.')
    st.subheader('Alert history')
    if s.alerts: st.dataframe(pd.DataFrame(s.alerts[::-1]),use_container_width=True)
    else: st.caption('No abnormal events recorded.')
    st.caption(
        'Analysis method: vibration deviation detection · '
        'Machine status is based on calibrated sensor data.'
    )

dashboard()
