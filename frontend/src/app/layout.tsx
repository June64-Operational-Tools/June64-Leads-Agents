import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "June64 Sales Agents",
  description: "Control panel for the June64 AI lead-generation team",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
