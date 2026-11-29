import type { Metadata } from "next";
import type { ReactNode } from "react";

import "./globals.css";

export const metadata: Metadata = {
  title: "The Briefing — News Intelligence",
  description: "A calm, source-first view of the day's reporting.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: ReactNode;
}>) {
  return (
    <html lang="en">
      <body>
        {children}
        <footer className="border-t border-line">
          <div className="mx-auto flex max-w-7xl flex-col gap-4 px-5 py-5 text-xs leading-5 text-muted sm:flex-row sm:items-end sm:justify-between sm:px-8 lg:px-12">
            <p className="max-w-2xl">
              Collection and analysis run locally. Source failures are shown, and
              generated claims stay linked to the articles they came from.
            </p>
            <p className="sm:text-right">
              Built by someone trying to simplify the news.{" "}
              <a
                href="https://www.linkedin.com/in/mukulmore/"
                target="_blank"
                rel="noopener noreferrer"
                className="font-semibold text-accent underline underline-offset-4 hover:text-ink"
              >
               Find him here↗
              </a>
            </p>
          </div>
        </footer>
      </body>
    </html>
  );
}
