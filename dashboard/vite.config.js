import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  // "npm run dev" uses the backend of the running Compose stack.
  server: { proxy: { '/api': 'http://localhost:8088', '/ws': { target: 'ws://localhost:8088', ws: true } } },
});
