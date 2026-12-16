/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // A stray package-lock.json in the user's home folder otherwise makes
  // Turbopack guess the wrong workspace root.
  turbopack: { root: __dirname },
  // The rewrite proxy gives up after 30 s by default; ingestion can take minutes.
  experimental: { proxyTimeout: 30 * 60 * 1000 },
  // next/image is not used. This turns off the public image optimizer endpoint,
  // the target of several Next.js security advisories.
  images: { unoptimized: true },
  async rewrites() {
    return [
      {
        source: "/api/backend/:path*",
        destination: `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/api/v1/:path*`,
      },
    ];
  },
};

module.exports = nextConfig;
