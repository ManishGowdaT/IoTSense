import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const dataMode = (process.env.VITE_DATA_MODE || env.VITE_DATA_MODE || 'sample').trim();
  if (!['sample', 'simulation', 'live'].includes(dataMode)) {
    throw new Error('VITE_DATA_MODE must be sample, simulation or live.');
  }
  const apiProxy = {
    '/api': {
      target: env.VITE_BACKEND_ORIGIN || 'http://127.0.0.1:8000',
      changeOrigin: true,
    },
  };
  return {
    plugins: [react()],
    server: {
      fs: { allow: [process.cwd()] },
      proxy: apiProxy,
    },
    preview: { proxy: apiProxy },
  };
});
