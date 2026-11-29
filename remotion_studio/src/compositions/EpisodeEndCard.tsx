import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'remotion';

export interface EpisodeEndCardProps {
  gameTitle: string;
  nextSubtitle: string;
}

export const EpisodeEndCard: React.FC<EpisodeEndCardProps> = ({gameTitle, nextSubtitle}) => {
  const frame = useCurrentFrame();
  const {fps, durationInFrames} = useVideoConfig();

  const enter = spring({
    frame,
    fps,
    config: {damping: 18, stiffness: 140, mass: 0.85},
  });

  const fadeOut = interpolate(
    frame,
    [Math.max(20, durationInFrames - 12), durationInFrames],
    [1, 0],
    {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'},
  );

  const opacity = Math.min(1, enter) * fadeOut;

  return (
    <AbsoluteFill
      style={{
        backgroundColor: 'transparent',
        border: '28px solid rgba(244, 241, 234, 0.92)',
        boxSizing: 'border-box',
        padding: '64px 78px',
        opacity,
      }}
    >
      <div
        style={{
          color: '#F4F1EA',
          fontFamily: '"Didot", "Bodoni 72", "Georgia", serif',
          fontSize: 54,
          fontWeight: 700,
          letterSpacing: '0.04em',
          textTransform: 'uppercase',
          transform: `translateY(${interpolate(enter, [0, 1], [14, 0])}px)`,
          textShadow: '0 4px 10px rgba(8, 10, 14, 0.92), 0 10px 24px rgba(8, 10, 14, 0.84)',
        }}
      >
        {gameTitle}
      </div>
      <div
        style={{
          width: `${Math.round(360 * Math.min(1, enter))}px`,
          height: 2,
          marginTop: 12,
          marginBottom: 12,
          backgroundColor: 'rgba(244, 241, 234, 0.70)',
        }}
      />
      <div
        style={{
          color: '#E4DFD4',
          fontFamily: '"Didot", "Bodoni 72", "Georgia", serif',
          fontSize: 32,
          fontWeight: 600,
          letterSpacing: '0.06em',
          textTransform: 'uppercase',
          textShadow: '0 3px 8px rgba(8, 10, 14, 0.92)',
        }}
      >
        {nextSubtitle}
      </div>
    </AbsoluteFill>
  );
};
