import { useEffect, useRef, useState } from 'react';
import WaveSurfer from 'wavesurfer.js';
import { Pause, Play, Repeat, Square } from 'lucide-react';
import { useVolume } from '../context/VolumeContext';

interface AudioPlayerProps {
  src: string;
  isLoop?: boolean;
  height?: number;
  compact?: boolean;
  lufsMeasured?: number | null;
  actualDurationSec?: number | null;
  label?: string;
}

function formatTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return '0:00.0';
  const mins = Math.floor(sec / 60);
  const rem = sec - mins * 60;
  return `${mins}:${rem < 10 ? '0' : ''}${rem.toFixed(1)}`;
}

export function AudioPlayer({
  src,
  isLoop = false,
  height = 46,
  compact = false,
  lufsMeasured,
  actualDurationSec,
  label,
}: AudioPlayerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const wsRef = useRef<WaveSurfer | null>(null);
  const loopSeamRef = useRef(false);
  const { effectiveVolume } = useVolume();
  const effectiveVolumeRef = useRef(effectiveVolume);
  effectiveVolumeRef.current = effectiveVolume;

  const [isReady, setIsReady] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [loopSeamActive, setLoopSeamActive] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(actualDurationSec ?? 0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loopSeamRef.current = loopSeamActive;
  }, [loopSeamActive]);

  useEffect(() => {
    if (!containerRef.current) return;
    setIsReady(false);
    setIsPlaying(false);
    setLoopSeamActive(false);
    setCurrentTime(0);
    setError(null);

    const ws = WaveSurfer.create({
      container: containerRef.current,
      waveColor: '#cbd5e1',
      progressColor: '#1f4e78',
      cursorColor: '#b45309',
      cursorWidth: 2,
      barWidth: 2,
      barGap: 1,
      barRadius: 2,
      height,
      normalize: true,
      url: src,
    });

    wsRef.current = ws;
    ws.setVolume(effectiveVolumeRef.current);

    ws.on('ready', () => {
      setIsReady(true);
      setDuration(ws.getDuration());
      ws.setVolume(effectiveVolumeRef.current);
    });

    ws.on('audioprocess', () => {
      setCurrentTime(ws.getCurrentTime());
    });

    ws.on('seeking', () => {
      setCurrentTime(ws.getCurrentTime());
    });

    ws.on('play', () => setIsPlaying(true));
    ws.on('pause', () => setIsPlaying(false));

    ws.on('finish', () => {
      if (loopSeamRef.current) {
        // Seam preview loops continuously from 0 after wrapping past the end
        ws.setTime(0);
        ws.play().catch(() => {});
      } else {
        setIsPlaying(false);
      }
    });

    ws.on('error', (err) => {
      setError(typeof err === 'string' ? err : err?.message || 'Unable to load audio');
    });

    return () => {
      ws.destroy();
      wsRef.current = null;
    };
  }, [src, height]);

  useEffect(() => {
    wsRef.current?.setVolume(effectiveVolume);
  }, [effectiveVolume]);

  const togglePlay = () => {
    const ws = wsRef.current;
    if (!ws || !isReady) return;
    if (isPlaying) {
      ws.pause();
    } else {
      setLoopSeamActive(false);
      ws.play().catch(() => {});
    }
  };

  const stopPlayback = () => {
    const ws = wsRef.current;
    if (!ws) return;
    setLoopSeamActive(false);
    ws.stop();
    setCurrentTime(0);
  };

  const handleLoopSeamPreview = () => {
    const ws = wsRef.current;
    if (!ws || !isReady) return;
    if (loopSeamActive && isPlaying) {
      setLoopSeamActive(false);
      ws.pause();
      return;
    }
    const dur = ws.getDuration();
    const startAt = Math.max(0, dur - 3.0);
    setLoopSeamActive(true);
    loopSeamRef.current = true;
    ws.setTime(startAt);
    ws.play().catch(() => {});
  };

  return (
    <div className="audio-player">
      {label && (
        <div className="row-between small">
          <strong style={{ color: 'var(--navy)' }}>{label}</strong>
          <span className="mono muted">
            {actualDurationSec != null ? `${actualDurationSec.toFixed(2)}s` : ''}
            {lufsMeasured != null ? ` · ${lufsMeasured.toFixed(1)} LUFS` : ''}
          </span>
        </div>
      )}

      <div className="audio-player-wave">
        <div ref={containerRef} />
        {!isReady && !error && (
          <div
            className="small muted"
            style={{
              position: 'absolute',
              inset: 0,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              background: 'rgba(255,255,255,0.8)',
            }}
          >
            Loading waveform…
          </div>
        )}
        {error && (
          <div className="small" style={{ color: 'var(--block)', padding: '6px 4px' }}>
            Audio unavailable: {error}
          </div>
        )}
      </div>

      <div className="audio-player-controls">
        <div className="audio-player-left">
          <button
            type="button"
            className="btn btn-sm btn-primary"
            onClick={togglePlay}
            disabled={!isReady}
            aria-label={isPlaying ? 'Pause audio' : 'Play audio'}
          >
            {isPlaying ? <Pause size={13} /> : <Play size={13} />}
            {!compact && (isPlaying ? 'Pause' : 'Play')}
          </button>

          <button
            type="button"
            className="btn btn-sm"
            onClick={stopPlayback}
            disabled={!isReady}
            aria-label="Stop audio"
            title="Stop"
          >
            <Square size={12} />
          </button>

          {isLoop && (
            <button
              type="button"
              className={`btn btn-sm ${loopSeamActive ? 'btn-accent' : ''}`}
              onClick={handleLoopSeamPreview}
              disabled={!isReady}
              title="Seek to 3 seconds before the end and loop continuously to audition the crossfade seam"
            >
              <Repeat size={12} />
              Loop Seam Preview
            </button>
          )}
        </div>

        <div className="row-gap">
          {!label && lufsMeasured != null && (
            <span className="badge badge-muted mono">{lufsMeasured.toFixed(1)} LUFS</span>
          )}
          <span className="audio-player-time mono">
            {formatTime(currentTime)} / {formatTime(duration)}
          </span>
        </div>
      </div>
    </div>
  );
}
