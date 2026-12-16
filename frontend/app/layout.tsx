import type { Metadata } from "next";
import "../styles/globals.css";
import { Toaster } from "react-hot-toast";

export const metadata: Metadata = {
  title: "AI Assistant — Cegid",
  description: "Intelligent RAG-powered documentation assistant",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        {children}
        <Toaster
          position="top-right"
          toastOptions={{
            style: {
              background: "#1A1A2E",
              color: "#E8E8FC",
              borderRadius: "10px",
              fontSize: "0.875rem",
            },
          }}
        />
      </body>
    </html>
  );
}
