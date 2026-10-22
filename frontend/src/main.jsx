import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import './fonts.js';
import './styles.css';

let Root = App;
if (import.meta.env.DEV && new URLSearchParams(window.location.search).has('kit')) {
  const { default: Kit } = await import('./Kit.jsx');
  Root = Kit;
}

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>,
);
