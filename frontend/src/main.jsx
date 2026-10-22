import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import './fonts.js';
import './styles.css';

// Two looks are being compared: ?v=a (violet night, script headings) and ?v=b
// (pine night, serif headings). The chosen one will become the only one.
const variant = new URLSearchParams(window.location.search).get('v') === 'b' ? 'b' : 'a';
document.documentElement.dataset.variant = variant;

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
