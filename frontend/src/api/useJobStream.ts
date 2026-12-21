import { useEffect, useRef, useState } from 'react';
import { api } from './client';
import type { Job } from './types';

interface UseJobStreamOptions {
  projectId?: string;
  onJobTerminal?: (job: Job) => void;
}

export function useJobStream({ projectId, onJobTerminal }: UseJobStreamOptions) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [connected, setConnected] = useState(false);
  const terminalRef = useRef(onJobTerminal);
  terminalRef.current = onJobTerminal;
  const seenTerminalIds = useRef<Set<string>>(new Set());

  useEffect(() => {
    let active = true;
    seenTerminalIds.current.clear();

    api
      .listJobs(projectId)
      .then((initial) => {
        if (!active) return;
        setJobs(initial);
        for (const j of initial) {
          if (j.status === 'completed' || j.status === 'failed' || j.status === 'cancelled') {
            seenTerminalIds.current.add(`${j.id}:${j.status}`);
          }
        }
      })
      .catch(() => {
        // Backend may be starting up; SSE will populate once connected
      });

    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    const es = new EventSource(`/api/jobs/stream${qs}`);

    es.onopen = () => {
      if (active) setConnected(true);
    };

    const handleJob = (ev: MessageEvent) => {
      if (!active) return;
      try {
        const job = JSON.parse(ev.data) as Job;
        if (projectId && job.project_id !== projectId) return;

        setJobs((prev) => {
          const idx = prev.findIndex((j) => j.id === job.id);
          if (idx === -1) return [job, ...prev];
          const next = [...prev];
          next[idx] = job;
          return next;
        });

        if (
          job.status === 'completed' ||
          job.status === 'failed' ||
          job.status === 'cancelled'
        ) {
          const key = `${job.id}:${job.status}`;
          if (!seenTerminalIds.current.has(key)) {
            seenTerminalIds.current.add(key);
            terminalRef.current?.(job);
          }
        }
      } catch {
        // Ignore malformed SSE keepalives
      }
    };

    es.addEventListener('job_update', handleJob);
    es.onmessage = handleJob;
    es.onerror = () => {
      if (active) setConnected(false);
    };

    return () => {
      active = false;
      es.close();
    };
  }, [projectId]);

  const activeJobs = jobs.filter((j) => j.status === 'queued' || j.status === 'running');

  return { jobs, activeJobs, connected };
}
