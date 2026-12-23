import React from 'react';
import type {TransitionPresentation, TransitionPresentationComponentProps} from '@remotion/transitions';
import {AbsoluteFill} from 'remotion';

const Sweep: React.FC<TransitionPresentationComponentProps<Record<string, never>>> = ({children, presentationDirection, presentationProgress}) => {
  if (presentationDirection === 'exiting') return <AbsoluteFill>{children}</AbsoluteFill>;
  const p = presentationProgress;
  return <AbsoluteFill>
    <AbsoluteFill style={{opacity:p}}>{children}</AbsoluteFill>
    <AbsoluteFill style={{pointerEvents:'none', opacity:Math.sin(Math.PI*p)*.52, background:`linear-gradient(100deg, transparent ${Math.max(0,p*130-35)}%, rgba(57,217,255,.05) ${Math.max(0,p*130-12)}%, rgba(139,245,255,.65) ${p*130}%, transparent ${Math.min(150,p*130+4)}%)`, mixBlendMode:'screen'}} />
  </AbsoluteFill>;
};
export const energyTransition = (): TransitionPresentation<Record<string, never>> => ({component:Sweep,props:{}});
