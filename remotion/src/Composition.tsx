import React from 'react';
import {AbsoluteFill, Composition, interpolate, staticFile, useCurrentFrame} from 'remotion';
import {Audio, Video} from '@remotion/media';
import {TransitionSeries, linearTiming} from '@remotion/transitions';
import {energyTransition} from './EnergyTransition';

const fps = 30;
const transition = 12;
const duration = 3834;
const ease = {extrapolateLeft: 'clamp' as const, extrapolateRight: 'clamp' as const};

const Clip: React.FC<{file:string; frames:number}> = ({file, frames}) => {
  const frame = useCurrentFrame();
  const volume = Math.min(interpolate(frame,[0,8],[0,1],ease), interpolate(frame,[frames-8,frames],[1,0],ease));
  return <Video aria-label={file} src={staticFile('public-tour.mp4')} volume={volume} style={{width:'100%', height:'100%', objectFit:'cover'}} />;
};

const Story: React.FC = () => {
  const frame = useCurrentFrame();
  const musicVolume = interpolate(frame,[0,30,duration-45,duration],[0,.075,.075,0],ease);
  return <AbsoluteFill style={{backgroundColor:'#07131f'}}>
    <TransitionSeries>
      <TransitionSeries.Sequence name="园区与产品场景" durationInFrames={450}><Clip file="finalclip_1.mp4" frames={450} /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={energyTransition()} timing={linearTiming({durationInFrames:transition})} />
      <TransitionSeries.Sequence name="光伏场景 1" durationInFrames={420}><Clip file="pvclip1.mp4" frames={420} /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={energyTransition()} timing={linearTiming({durationInFrames:transition})} />
      <TransitionSeries.Sequence name="光伏场景 2" durationInFrames={390}><Clip file="pvclip2.mp4" frames={390} /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={energyTransition()} timing={linearTiming({durationInFrames:transition})} />
      <TransitionSeries.Sequence name="光伏场景 3" durationInFrames={420}><Clip file="pvclip3.mp4" frames={420} /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={energyTransition()} timing={linearTiming({durationInFrames:transition})} />
      <TransitionSeries.Sequence name="产品功能与分析" durationInFrames={450}><Clip file="finalclip_7.mp4" frames={450} /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={energyTransition()} timing={linearTiming({durationInFrames:transition})} />
      <TransitionSeries.Sequence name="方案与决策" durationInFrames={390}><Clip file="finalclip_8.mp4" frames={390} /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={energyTransition()} timing={linearTiming({durationInFrames:transition})} />
      <TransitionSeries.Sequence name="电网稳定控制示意" durationInFrames={570}><Clip file="finalclip_12.mp4" frames={570} /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={energyTransition()} timing={linearTiming({durationInFrames:transition})} />
      <TransitionSeries.Sequence name="报告与审核" durationInFrames={420}><Clip file="finalclip_10.mp4" frames={420} /></TransitionSeries.Sequence>
      <TransitionSeries.Transition presentation={energyTransition()} timing={linearTiming({durationInFrames:transition})} />
      <TransitionSeries.Sequence name="结尾" durationInFrames={420}><Clip file="finalclip_11.mp4" frames={420} /></TransitionSeries.Sequence>
    </TransitionSeries>
    <Audio name="公开版静音轨" src={staticFile('media/music.wav')} volume={musicVolume} loop />
  </AbsoluteFill>;
};

export const MyComposition: React.FC = () => <Composition id="EnergyOps" component={Story} durationInFrames={duration} fps={fps} width={1024} height={576} />;
