import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";

// In dev, proxy /api to the Flask server. In production nginx does the same.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": "http://localhost:5000" } },
});
