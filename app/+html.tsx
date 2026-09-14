import { ScrollViewStyleReset } from 'expo-router/html';
import type { ReactNode } from 'react';

export default function Root({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        <meta charSet="utf-8" />
        <meta httpEquiv="X-UA-Compatible" content="IE=edge" />
        <meta name="viewport" content="width=device-width, initial-scale=1, shrink-to-fit=no" />
        <ScrollViewStyleReset />
        <style dangerouslySetInnerHTML={{ __html: canvasBackground }} />
      </head>
      <body>{children}</body>
    </html>
  );
}

// Matches color.bg.canvas so the first paint does not flash a light page.
const canvasBackground = `
body {
  background-color: #0B1014;
}`;
