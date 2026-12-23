import { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { getToken, signedOut } from './api.js';

const SocketContext = createContext(null);

/* Keeps one authenticated WebSocket open and reconnects with a growing delay.
 * `epoch` goes up whenever events may have been missed; pages reload their data when it changes. */
export function SocketProvider({ children }) {
  const socket = useRef(null);
  const listeners = useRef(new Set());
  const [connected, setConnected] = useState(false);
  const [epoch, setEpoch] = useState(0);

  useEffect(() => {
    let stopped = false;
    let retries = 0;
    let retryTimer;

    function connect() {
      const ws = new WebSocket(`${location.origin.replace(/^http/, 'ws')}/ws/staff`);
      socket.current = ws;
      let pongTimer;
      const ping = setInterval(() => {
        if (ws.readyState !== WebSocket.OPEN) return;
        ws.send(JSON.stringify({ type: 'ping' }));
        clearTimeout(pongTimer);
        pongTimer = setTimeout(onClose, 10000); // no answer: the link is dead
      }, 25000);

      let closed = false;
      function onClose(event) {
        if (closed) return;
        closed = true;
        clearInterval(ping);
        clearTimeout(pongTimer);
        ws.close();
        setConnected(false);
        if (stopped) return;
        if (event?.code === 4401) return signedOut('Your session has ended. Please sign in again.');
        const delay = Math.min(500 * 2 ** retries++, 10000);
        retryTimer = setTimeout(connect, delay / 2 + Math.random() * (delay / 2));
      }

      ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token: getToken() }));
      ws.onclose = onClose;
      ws.onmessage = ({ data }) => {
        const frame = JSON.parse(data);
        if (frame.type === 'pong') return clearTimeout(pongTimer);
        if (frame.type === 'ready') { retries = 0; setConnected(true); }
        if (['ready', 'resync', 'access.changed'].includes(frame.type)) setEpoch((n) => n + 1);
        listeners.current.forEach((listener) => listener(frame.type, frame.data));
      };
    }

    // Back on the network: try now instead of waiting for the delay.
    function online() { clearTimeout(retryTimer); if (socket.current.readyState > WebSocket.OPEN) connect(); }

    connect();
    window.addEventListener('online', online);
    return () => { stopped = true; clearTimeout(retryTimer); window.removeEventListener('online', online); socket.current?.close(); };
  }, []);

  const value = useMemo(() => ({
    connected,
    epoch,
    send: (type, fields) => {
      if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify({ type, ...fields }));
    },
    listen: (listener) => {
      listeners.current.add(listener);
      return () => listeners.current.delete(listener);
    },
  }), [connected, epoch]);

  return <SocketContext.Provider value={value}>{children}</SocketContext.Provider>;
}

export const useSocket = () => useContext(SocketContext);

/* Calls `handler(type, data)` for every event. The latest handler is always used. */
export function useSocketEvent(handler) {
  const { listen } = useSocket();
  const latest = useRef(handler);
  useEffect(() => { latest.current = handler; });
  useEffect(() => listen((type, data) => latest.current(type, data)), []); // eslint-disable-line
}
