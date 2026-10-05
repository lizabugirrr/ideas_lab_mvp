import type { NextConfig } from "next";

// Усі запити /api/* проксіюються на FastAPI, тож браузер працює з одним origin.
const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // Самодостатня збірка для Docker (див. Dockerfile у корені)
  output: "standalone",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;
