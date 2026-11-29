import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';

export interface ShortsEndCtaProps {
  line1: string;
  line2: string;
}

export const ShortsEndCta: React.FC<ShortsEndCtaProps> = ({line1, line2}) => {
  const frame = useCurrentFrame();
  const {fps, durationInFrames} = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: {damping: 18, stiffness: 160, mass: 0.8},
  });

  const ruleProgress = interpolate(frame, [4, 20], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const fadeOut = interpolate(
    frame,
    [Math.max(15, durationInFrames - 8), durationInFrames],
    [1, 0],
    {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'},
  );

  const opacity = Math.min(1, enter) * fadeOut;

  return (
    <AbsoluteFill
      style={{
        backgroundColor: 'transparent',
        justifyContent: 'center',
        alignItems: 'center',
        padding: '0 48px',
        opacity,
      }}
    >
      <div
        style={{
          color: '#F4F1EA',
          fontFamily: '"Didot", "Bodoni 72", "Georgia", serif',
          fontSize: 40,
          fontWeight: 700,
          letterSpacing: '0.05em',
          textAlign: 'center',
          textTransform: 'uppercase',
          transform: `translateY(${interpolate(enter, [0, 1], [10, 0])}px)`,
          textShadow: '0 3px 8px rgba(8, 10, 14, 0.94), 0 8px 20px rgba(8, 10, 14, 0.85)',
        }}
      >
        {line1}
      </div>
      <div
        style={{
          width: `${Math.round(420 * ruleProgress)}px`,
          height: 2,
          marginTop: 10,
          marginBottom: 10,
          backgroundColor: 'rgba(244, 241, 234, 0.65)',
          boxShadow: '0 2px 8px rgba(8, 10, 14, 0.75)',
        }}
      />
      <div
        style={{
          color: '#E4DFD4',
          fontFamily: '"Didot", "Bodoni 72", "Georgia", serif',
          fontSize: 28,
          fontWeight: 600,
          letterSpacing: '0.08em',
          textAlign: 'center',
          textTransform: 'uppercase',
          textShadow: '0 2px 6px rgba(8, 10, 14, 0.92), 0 6px 16px rgba(8, 10, 14, 0.84)',
        }}
      >
        {line2}
      </div>
    </AbsoluteFill>
  );
};
