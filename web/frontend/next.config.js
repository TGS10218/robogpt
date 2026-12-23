/** @type {import('next').NextConfig} */
const path = require("path");
const { execSync } = require("child_process");

function resolveBuildId() {
  const fromEnv = process.env.FRONTEND_BUILD_ID;
  if (fromEnv !== undefined && fromEnv !== "") {
    return fromEnv;
  }
  try {
    return execSync("git describe --tags --always --dirty", {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
  } catch {
    return "unknown";
  }
}

const nextConfig = {
  env: {
    // 화면 식별용 git describe. 토큰·호스트 IP 를 넣지 않는다.
    BUILD_IDENTITY: resolveBuildId(),
  },
  output: 'standalone',
  experimental: {
    // @shared is outside this Next.js project, but inside the repository.
    externalDir: true,
    outputFileTracingRoot: path.resolve(__dirname, "../.."),
  },
  webpack: (config) => {
    config.resolve.alias["@shared"] = path.resolve(__dirname, "../../shared");
    return config;
  },
  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination: 'http://host.docker.internal:8000/api/:path*',
      },
      // Cookie Path=/stream (web-api Set-Cookie). Do not move this under /api/stream
      // or the browser will not send the cookie. Query-string tickets are forbidden.
      // Pages API proxy routes are also forbidden (§2-3 write-path rule); this rewrite
      // is GET visualization only. MJPEG buffering must be checked against #54's
      // gateway — Next must not wrap this as a buffered pages/api handler.
      {
        source: '/stream/:path*',
        destination: 'http://host.docker.internal:8081/stream/:path*',
      },
    ];
  },
  async headers() {
    return [
      {
        source: '/stream/:path*',
        headers: [{ key: 'Cache-Control', value: 'no-store' }],
      },
    ];
  },
};

module.exports = nextConfig;
