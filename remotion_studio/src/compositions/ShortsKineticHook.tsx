import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';

export interface ShortsKineticHookProps {
  hookText: string;
}

export const ShortsKineticHook: React.FC<ShortsKineticHookProps> = ({hookText}) => {
  const frame = useCurrentFrame();
  const {fps, durationInFrames} = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: {damping: 16, stiffness: 180, mass: 0.7},
  });

  const fadeOut = interpolate(
    frame,
    [Math.max(10, durationInFrames - 9), durationInFrames],
    [1, 0],
    {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'},
  );

  const opacity = Math.min(1, enter) * fadeOut;
  const translateY = interpolate(enter, [0, 1], [16, 0]);
  const scale = interpolate(enter, [0, 1], [0.96, 1]);

  return (
    <AbsoluteFill
      style={{
        backgroundColor: 'transparent',
        justifyContent: 'center',
        alignItems: 'center',
        padding: '0 64px',
      }}
    >
      <div
        style={{
          color: '#F4F1EA',
          fontFamily: '"Didot", "Bodoni 72", "Georgia", serif',
          fontSize: hookText.length > 26 ? 48 : 58,
          fontWeight: 700,
          letterSpacing: '0.04em',
          lineHeight: 1.12,
          textAlign: 'center',
          textTransform: 'uppercase',
          opacity,
          transform: `translateY(${translateY}px) scale(${scale})`,
          textShadow: '0 3px 6px rgba(8, 10, 14, 0.94), 0 8px 22px rgba(8, 10, 14, 0.86)',
        }}
      >
        {hookText}
      </div>
    </AbsoluteFill>
  );
};
