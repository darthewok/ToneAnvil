import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';

const STORAGE_VOL_KEY = 'toneanvil_global_volume';
const STORAGE_MUTED_KEY = 'toneanvil_global_muted';
const DEFAULT_VOLUME = 0.85;

interface VolumeContextValue {
  volume: number; // 0..1
  muted: boolean;
  effectiveVolume: number; // 0..1
  setVolume: (next: number) => void;
  toggleMute: () => void;
}

const VolumeContext = createContext<VolumeContextValue | null>(null);

function readStoredVolume(): number {
  try {
    const raw = window.localStorage.getItem(STORAGE_VOL_KEY);
    if (raw !== null) {
      const parsed = Number(raw);
      if (Number.isFinite(parsed) && parsed >= 0 && parsed <= 1) {
        return parsed;
      }
    }
  } catch {
    // ignore storage errors
  }
  return DEFAULT_VOLUME;
}

function readStoredMuted(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_MUTED_KEY) === 'true';
  } catch {
    return false;
  }
}

export function VolumeProvider({ children }: { children: ReactNode }) {
  const [volume, setVolumeState] = useState<number>(() => readStoredVolume());
  const [muted, setMuted] = useState<boolean>(() => readStoredMuted());
  const lastNonZeroRef = useRef<number>(volume > 0 ? volume : DEFAULT_VOLUME);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_VOL_KEY, String(volume));
      window.localStorage.setItem(STORAGE_MUTED_KEY, String(muted));
    } catch {
      // ignore storage errors
    }
  }, [volume, muted]);

  const setVolume = useCallback((next: number) => {
    const clamped = Math.min(1, Math.max(0, next));
    if (clamped > 0) {
      lastNonZeroRef.current = clamped;
      setVolumeState(clamped);
      setMuted(false);
    } else {
      setVolumeState(0);
      setMuted(true);
    }
  }, []);

  const toggleMute = useCallback(() => {
    setMuted((prevMuted) => {
      if (prevMuted) {
        setVolumeState((curr) => (curr > 0 ? curr : lastNonZeroRef.current || DEFAULT_VOLUME));
        return false;
      }
      return true;
    });
  }, []);

  const effectiveVolume = muted ? 0 : volume;

  return (
    <VolumeContext.Provider value={{ volume, muted, effectiveVolume, setVolume, toggleMute }}>
      {children}
    </VolumeContext.Provider>
  );
}

export function useVolume(): VolumeContextValue {
  const ctx = useContext(VolumeContext);
  if (!ctx) {
    throw new Error('useVolume must be used inside a VolumeProvider');
  }
  return ctx;
}
