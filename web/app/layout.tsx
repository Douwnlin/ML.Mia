import "./globals.css";

import type { Metadata, Viewport } from "next";
import { ReactNode } from "react";

import AppFrame from "@/components/AppFrame";
import PwaUpdater from "@/components/PwaUpdater";


export const metadata: Metadata = {
  title: "Mia — Trading System",
  description: "Mia AI Trading Command Center",
  applicationName: "Mia Trading",
  manifest: "/manifest.json",
  icons: {
    icon: [
      { url: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/icon-192.png" }],
  },
};

export const viewport: Viewport = {
  themeColor: "#0B0F1A",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-[#0B0F1A] text-white">
        <PwaUpdater />
        <AppFrame>{children}</AppFrame>
      </body>
    </html>
  );
}
