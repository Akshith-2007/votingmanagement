import './globals.css'

export const metadata = {
  title: 'Supabase Voting App',
  description: 'A simple voting app connected to Supabase',
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  )
}
