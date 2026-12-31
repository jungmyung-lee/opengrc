import type { NextConfig } from 'next';
const nextConfig: NextConfig = {
  // Preserve Django's exact API paths, including trailing slashes on POST.
  skipTrailingSlashRedirect: true,
  reactStrictMode: true,
  devIndicators: { position: 'bottom-right' },
  distDir: process.env.NODE_ENV === 'development' ? '.next-dev' : '.next',
};
export default nextConfig;
