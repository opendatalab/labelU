import { useEffect, useMemo, useRef, useState } from 'react';
import { useParams, useRevalidator } from 'react-router-dom';

import WebSocketClient from '@/classes/WebsocketClient';

import useMe from './useMe';

export type SampleWsStatus = 'connecting' | 'connected' | 'disconnected';

export interface TaskSampleUser {
  user_id: number;
  username: string;
  task_id: number;
  sample_id: number;
}

function getLatestAuthToken(): string | null {
  const rawToken = localStorage.getItem('token');
  if (!rawToken) {
    return null;
  }

  const parts = rawToken.trim().split(/\s+/);
  return parts.length > 1 ? parts[1] : parts[0];
}

export default function useSampleWs(): [TaskSampleUser[], TaskSampleUser[], SampleWsStatus] {
  const routeParams = useParams();
  const revalidator = useRevalidator();
  const me = useMe();
  const [connections, setConnections] = useState<TaskSampleUser[]>([]);
  const [wsStatus, setWsStatus] = useState<SampleWsStatus>('connecting');
  const host = window.location.host;
  const wsRef = useRef<WebSocketClient | null>(null);

  const currentSampleUsers = useMemo(() => {
    return connections.filter((item) => item.sample_id === +routeParams.sampleId!);
  }, [connections, routeParams.sampleId]);

  useEffect(() => {
    if (!routeParams.taskId || !routeParams.sampleId) {
      return;
    }

    setWsStatus('connecting');
    const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocketClient(() => {
      const latestToken = getLatestAuthToken();
      if (!latestToken) {
        return null;
      }

      return `${protocol}://${host}/ws/task/${routeParams.taskId}/${
        routeParams.sampleId
      }?token=${encodeURIComponent(latestToken)}`;
    });

    wsRef.current = ws;

    const handleConnect = () => {
      setWsStatus('connected');
    };

    const handleDisconnect = () => {
      setWsStatus('disconnected');
      setConnections([]);
    };

    const handlePeers = (data: TaskSampleUser[]) => {
      setConnections(Array.isArray(data) ? data : []);
    };

    ws.on('connect', handleConnect);
    ws.on('disconnect', handleDisconnect);
    ws.on('peers', handlePeers);

    if (!ws.ws) {
      setWsStatus('disconnected');
    }

    return () => {
      ws.destroy();
      if (wsRef.current === ws) {
        wsRef.current = null;
      }
    };
  }, [host, routeParams.sampleId, routeParams.taskId]);

  useEffect(() => {
    const ws = wsRef.current;
    if (!ws) {
      return;
    }

    const isMeCurrentEditor = currentSampleUsers[0]?.user_id === me.data?.id;
    const handleSampleUpdate = (data: TaskSampleUser) => {
      if (!isMeCurrentEditor && data.user_id !== me.data?.id && data.sample_id === +routeParams.sampleId!) {
        revalidator.revalidate();
      }
    };

    ws.on('update', handleSampleUpdate);

    return () => {
      ws.off('update', handleSampleUpdate);
    };
  }, [currentSampleUsers, me.data?.id, revalidator, routeParams.sampleId, wsStatus]);

  return [currentSampleUsers, connections, wsStatus];
}
