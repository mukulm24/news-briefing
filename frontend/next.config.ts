import type { NextConfig } from "next";
import { networkInterfaces } from "node:os";

const privateAddress = (address: string) =>
  address.startsWith("10.") ||
  address.startsWith("192.168.") ||
  /^172\.(1[6-9]|2\d|3[01])\./.test(address);

const tailscaleAddress = (address: string) => {
  const [firstOctet, secondOctet] = address.split(".");
  const secondOctetNumber = Number(secondOctet);
  return (
    firstOctet === "100" &&
    secondOctetNumber >= 64 &&
    secondOctetNumber <= 127
  );
};

const lanOrigins = Object.values(networkInterfaces())
  .flatMap((interfaces) => interfaces ?? [])
  .filter(
    (network) =>
      network.family === "IPv4" &&
      !network.internal &&
      (privateAddress(network.address) || tailscaleAddress(network.address)),
  )
  .map((network) => network.address);

const allowedDevOrigins = [
  ...lanOrigins,
  ...(process.env.NEWS_AGENT_ALLOWED_DEV_ORIGINS ?? "").split(","),
].map((origin) => origin.trim()).filter(Boolean);

const nextConfig: NextConfig = {
  ...(allowedDevOrigins.length ? { allowedDevOrigins } : {}),
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: "http://127.0.0.1:8000/api/:path*",
      },
    ];
  },
};

export default nextConfig;
