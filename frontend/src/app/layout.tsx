import type { Metadata } from "next";
import { Inter, Noto_Sans_Arabic } from "next/font/google";
import { Providers } from "@/components/providers";

import "./globals.css";

const inter = Inter({ variable: "--font-inter", subsets: ["latin"] });
// Not preloaded: most pages (the ERP, the English shop) never draw an Arabic glyph, and the
// font's unicode-range still fetches it the moment one does.
const notoArabic = Noto_Sans_Arabic({ variable: "--font-arabic", subsets: ["arabic"], preload: false });

export const metadata: Metadata = {
  title: {
    default: "Jhenaidah Building Materials & Hardware",
    template: "%s | Jhenaidah",
  },
  description: "ERP, POS and online store for Jhenaidah Building Materials & Hardware, Qatar.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  // Arabic/RTL routing arrives with the i18n work in a later phase; English is the default.
  return (
    <html lang="en" dir="ltr" className={`${inter.variable} ${notoArabic.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col font-sans">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
