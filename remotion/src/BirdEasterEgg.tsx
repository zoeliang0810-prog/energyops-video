import React from 'react';
import {AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame} from 'remotion';
import {Audio} from '@remotion/media';

const clamp={extrapolateLeft:'clamp' as const,extrapolateRight:'clamp' as const};
export const BirdEasterEgg:React.FC=()=>{
  const f=useCurrentFrame();
  const entry=interpolate(f,[0,18],[0,1],clamp);
  return <AbsoluteFill style={{opacity:entry,background:'radial-gradient(ellipse at 74% 50%,#123d57 0%,#071c2e 45%,#061321 100%)',overflow:'hidden',fontFamily:'PingFang SC, sans-serif'}}>
    <div style={{position:'absolute',inset:0,opacity:.14,backgroundImage:'linear-gradient(#7ed9e9 1px, transparent 1px),linear-gradient(90deg,#7ed9e9 1px,transparent 1px)',backgroundSize:'72px 72px',translate:`${f*.17}px 0px`}} />
    <svg viewBox="0 0 1280 720" style={{position:'absolute',inset:0,width:'100%',height:'100%',opacity:.55}}>
      <path d="M -30 535 C 220 460 350 600 610 480 S 1000 315 1330 150" fill="none" stroke="#52dbe4" strokeWidth="2" strokeDasharray="1100" strokeDashoffset={interpolate(f,[0,100],[1100,0],clamp)}/>
      <circle cx="570" cy="493" r="4" fill="#a8ffff"/><circle cx="775" cy="402" r="4" fill="#a8ffff"/>
    </svg>
    <div style={{position:'absolute',left:115,top:264,color:'#eff9ff',opacity:interpolate(f,[22,48,120,145],[0,1,1,0],clamp)}}>
      <div style={{fontSize:53,fontWeight:700,letterSpacing:2}}>EnergyOps</div>
      <div style={{fontSize:23,marginTop:17,color:'#b8d8e2',letterSpacing:2}}>让每一次能源决策更清晰</div>
      <div style={{width:75,height:3,background:'#79e1e2',marginTop:26}} />
    </div>
    <Img src={staticFile('newfootage/red-bird.png')} style={{position:'absolute',width:310,left:795,top:210,filter:'drop-shadow(0 12px 22px rgba(0,0,0,.35))'}} />
    <Audio name="彩蛋音乐尾音" src={staticFile('media/music.wav')} trimBefore={30*125} volume={interpolate(f,[0,30,115,145],[0,.1,.1,0],clamp)} />
  </AbsoluteFill>;
};
