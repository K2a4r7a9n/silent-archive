import React from 'react';
import {Composition} from 'remotion';
import {ShortsKineticHook} from './compositions/ShortsKineticHook';
import {ShortsEndCta} from './compositions/ShortsEndCta';
import {EpisodeEndCard} from './compositions/EpisodeEndCard';

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="ShortsKineticHook"
        component={ShortsKineticHook}
        durationInFrames={54}
        fps={30}
        width={1080}
        height={240}
        defaultProps={{
          hookText: 'HIGH-STAKES SHOWDOWN',
        }}
      />
      <Composition
        id="ShortsEndCta"
        component={ShortsEndCta}
        durationInFrames={75}
        fps={30}
        width={1080}
        height={200}
        defaultProps={{
          line1: 'FULL EPISODE IN DESCRIPTION',
          line2: 'SUBSCRIBE FOR MORE 4K GAMEPLAY',
        }}
      />
      <Composition
        id="EpisodeEndCard"
        component={EpisodeEndCard}
        durationInFrames={120}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          gameTitle: 'Grand Theft Auto VI',
          nextSubtitle: 'WATCH NEXT EPISODE',
        }}
      />
    </>
  );
};
