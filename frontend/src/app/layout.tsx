import type { Metadata, Viewport } from "next";
import { Inter } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const inter = Inter({ variable: "--font-inter", subsets: ["latin", "cyrillic"] });

export const metadata: Metadata = {
  title: "Лазерна порізка — онлайн-замовлення",
  description: "Завантажте DXF, миттєво перевірте креслення, оберіть метал і отримайте ціну.",
};

export const viewport: Viewport = {
  themeColor: "#ffffff",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="uk" className={`${inter.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col bg-slate-100 text-slate-900">
        <header className="border-b border-slate-200 bg-white">
          <div className="mx-auto flex max-w-[1500px] items-center justify-between gap-4 px-3 py-3 sm:px-4">
            <Link href="/" className="flex items-center gap-2 font-semibold text-slate-900">
              <span className="grid h-7 w-7 place-items-center rounded-md bg-slate-900 text-xs text-white">⟋</span>
              Лазерна порізка
            </Link>
            <nav className="flex gap-4 text-sm text-slate-600">
              <Link href="/" className="py-1 hover:text-slate-900">Замовити</Link>
              <Link href="/operator" className="py-1 hover:text-slate-900">Оператор</Link>
            </nav>
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1500px] flex-1 px-3 py-4 sm:px-4 sm:py-5">{children}</main>
      </body>
    </html>
  );
}
