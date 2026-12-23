import React from 'react';
import {AbsoluteFill, Composition, Sequence, interpolate, staticFile, useCurrentFrame} from 'remotion';
import {Audio, Video} from '@remotion/media';
import captions from './captions.json';
import {BirdEasterEgg} from './BirdEasterEgg';

const fps=30;
const t=(seconds:number)=>Math.round(seconds*fps);
const opt={extrapolateLeft:'clamp' as const,extrapolateRight:'clamp' as const};
const Footage:React.FC<{file:string; trim?:number; fade?:boolean}> = ({file,trim=0,fade=true}) => {
  const frame=useCurrentFrame();
  return <AbsoluteFill style={{opacity:fade?interpolate(frame,[0,12],[0,1],opt):1,background:'#071321'}}>
    <Video muted src={staticFile('public-tour.mp4')} trimBefore={t(trim)} style={{width:'100%',height:'100%',objectFit:'cover',filter:file.includes('campus-')?'contrast(1.07) saturate(0.94)':'none'}} />
    {file.includes('campus-') && <AbsoluteFill style={{pointerEvents:'none',background:'radial-gradient(ellipse at center, transparent 50%, rgba(2,13,29,.30) 100%)'}} />}
  </AbsoluteFill>;
};
const OpeningShot:React.FC=()=>{
  const frame=useCurrentFrame();
  return <AbsoluteFill style={{overflow:'hidden'}}>
    <AbsoluteFill style={{scale:interpolate(frame,[0,198],[1,1.12],opt)}}><Footage file="newfootage/campus-tour.webm" fade={false}/></AbsoluteFill>
    <AbsoluteFill style={{background:'linear-gradient(90deg, rgba(2,12,27,.65), rgba(2,12,27,.1) 72%)',opacity:interpolate(frame,[18,45,155,195],[0,1,1,0],opt)}} />
    <div style={{position:'absolute',left:90,top:225,color:'#f4fbff',fontFamily:'PingFang SC, sans-serif',opacity:interpolate(frame,[22,50,155,193],[0,1,1,0],opt),translate:`0px ${interpolate(frame,[22,52],[16,0],opt)}px`}}>
      <div style={{fontSize:29,fontWeight:700,letterSpacing:4,color:'#8cecf0',textShadow:'0 2px 12px #061c2b'}}>EnergyOps</div>
      <div style={{fontSize:54,fontWeight:700,letterSpacing:3,marginTop:15,textShadow:'0 3px 18px #061c2b'}}>智慧园区能源管理</div>
      <div style={{width:92,height:3,marginTop:24,background:'#76e5e4',boxShadow:'0 0 16px #4bd6df'}}/>
    </div>
  </AbsoluteFill>;
};
const Subtitles:React.FC=()=>{
  const frame=useCurrentFrame(); const sec=frame/fps;
  const show=(sec>=21.25 && sec<88.375);
  const item=show?captions.find(c=>sec>=c.start && sec<c.end):undefined;
  if(!item) return null;
  return <div style={{position:'absolute',bottom:45,left:60,right:60,textAlign:'center',fontFamily:'PingFang SC, sans-serif',fontSize:29,fontWeight:600,color:'white',lineHeight:1.4,textShadow:'0 2px 4px #000, 0 0 10px #000, 1px 1px 2px #000'}}>{item.text}</div>;
};
const OpeningMusic:React.FC=()=>{
  const frame=useCurrentFrame();
  return <Audio name="开场背景音乐" src={staticFile('media/music.wav')} volume={interpolate(frame,[0,24,135,198],[0,.28,.28,0],opt)} />;
};
const Cinema:React.FC=()=> <AbsoluteFill style={{background:'#071321'}}>
  <Sequence name="园区三维模型漫游开场" from={0} durationInFrames={t(7)}><OpeningShot/></Sequence>
  <Sequence name="园区与产品故事" from={t(6.625)} durationInFrames={t(15)}><Footage file="media/finalclip_1.mp4"/></Sequence>
  <Sequence name="连续三维漫游：屋面光伏抬升、车棚与立面" from={t(21.25)} durationInFrames={t(40.275)}><Footage file="newfootage/campus-lift.webm" trim={7}/></Sequence>
  <Sequence name="实际操作：预测、参数与方案" from={t(61.125)} durationInFrames={t(27.65)}><Footage file="newfootage/product-actions.webm"/></Sequence>
  <Sequence name="电网稳定控制示意" from={t(88.375)} durationInFrames={t(19)}><Footage file="media/finalclip_12.mp4"/></Sequence>
  <Sequence name="方案报告与审核" from={t(107)} durationInFrames={t(14)}><Footage file="media/finalclip_10.mp4"/></Sequence>
  <Sequence name="产品总结" from={t(120.625)} durationInFrames={t(14)}><Footage file="media/finalclip_11.mp4"/></Sequence>
  <Sequence name="小红鸟彩蛋" from={t(133.8)} durationInFrames={145}><BirdEasterEgg/></Sequence>
  <Subtitles/>
  <Sequence name="开场音乐渐入渐出" from={0} durationInFrames={199}><OpeningMusic/></Sequence>
  <Audio name="公开版静音轨" src={staticFile('newfootage/master-audio.m4a')} />
</AbsoluteFill>;
export const CinematicComposition:React.FC=()=> <Composition id="EnergyOps-Cinematic" component={Cinema} durationInFrames={4159} fps={30} width={1280} height={720}/>;
