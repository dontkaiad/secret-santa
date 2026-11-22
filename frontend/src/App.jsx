import { useCallback, useEffect, useState } from 'react';
import { api as defaultApi, goToLogin } from './api.js';
import { TEXT, explain } from './text.js';
import { useKeyboardOpen } from './hooks/useKeyboardOpen.js';
import Garland from './components/Garland.jsx';
import Sky from './components/Sky.jsx';
import CursorTrail from './components/CursorTrail.jsx';
import Snow from './components/Snow.jsx';
import Trees from './components/Trees.jsx';
import TabBar from './components/TabBar.jsx';
import Home from './screens/Home.jsx';
import IncomingGift from './components/IncomingGift.jsx';
import MyCard from './screens/MyCard.jsx';
import Giftee from './screens/Giftee.jsx';
import Admin from './screens/Admin.jsx';
import NoAccess from './screens/NoAccess.jsx';
import ConfirmDialog from './components/ConfirmDialog.jsx';

export default function App({ api = defaultApi, redirect = goToLogin }) {
  const [view, setView] = useState({ kind: 'loading' });
  const [tab, setTab] = useState('home');
  const [dirty, setDirty] = useState(false);       // unsaved edits on the card screen
  const [pendingTab, setPendingTab] = useState(null);
  useKeyboardOpen();

  const load = useCallback(async (silent = false) => {
    try {
      const state = await api.get('/api/state');
      setView({ kind: 'ready', state });
    } catch (error) {
      // A quiet refresh that fails keeps what is on screen; only auth changes matter.
      if (silent && error.status !== 401 && error.status !== 403) return;
      if (error.status === 401) {
        const sent = redirect(error.data && error.data.login_url);
        setView(sent ? { kind: 'redirecting' } : { kind: 'noLogin' });
      } else if (error.status === 403) {
        setView({ kind: 'noAccess' });
      } else {
        setView({ kind: 'error', message: explain(error) });
      }
    }
  }, [api, redirect]);

  useEffect(() => {
    load();
  }, [load]);

  // Coming back to the tab: take a fresh server time and state (the countdown
  // runs from the server's clock, not the phone's).
  useEffect(() => {
    const onVisible = () => {
      if (!document.hidden) load(true);
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, [load]);

  const state = view.kind === 'ready' ? view.state : null;
  useEffect(() => {
    document.title = state && state.event_name ? `${state.event_name} · ${TEXT.appName}` : TEXT.appName;
  }, [state]);

  const selectTab = (id) => {
    if (id === tab) return;
    if (dirty) setPendingTab(id);
    else setTab(id);
  };

  let body;
  if (view.kind === 'ready') {
    const tabs = [
      { id: 'home', label: TEXT.tabs.home },
      { id: 'card', label: TEXT.tabs.card },
      { id: 'giftee', label: TEXT.tabs.giftee },
      ...(state.is_admin ? [{ id: 'admin', label: TEXT.tabs.admin }] : []),
    ];
    const screens = {
      home: <><IncomingGift state={state} api={api} /><Home state={state} /></>,
      card: <MyCard state={state} api={api} onDirtyChange={setDirty} />,
      giftee: <Giftee state={state} api={api} />,
      admin: <Admin state={state} api={api} />,
    };
    body = (
      <>
        <header className="top">
          <h1 className="display brand-title">{state.event_name || TEXT.appName}</h1>
        </header>
        <TabBar tabs={tabs} current={tab} onSelect={selectTab} />
        <main className={tab === 'home' || tab === 'card' ? 'content wide' : 'content'}>{screens[tab]}</main>
        {pendingTab ? (
          <ConfirmDialog
            title={TEXT.card.leaveTitle}
            text={TEXT.card.leaveText}
            cancelLabel={TEXT.card.stay}
            confirmLabel={TEXT.card.leave}
            onCancel={() => setPendingTab(null)}
            onConfirm={() => { setDirty(false); setTab(pendingTab); setPendingTab(null); }}
          />
        ) : null}
      </>
    );
  } else if (view.kind === 'noAccess') {
    body = <main className="content"><NoAccess {...TEXT.noAccess} /></main>;
  } else if (view.kind === 'noLogin') {
    body = <main className="content"><NoAccess {...TEXT.loginMissing} /></main>;
  } else if (view.kind === 'error') {
    body = (
      <main className="content">
        <section className="panel center" role="alert">
          <p>{view.message}</p>
          <button type="button" className="btn" onClick={() => load()}>{TEXT.retry}</button>
        </section>
      </main>
    );
  } else {
    body = <main className="content"><p className="muted center">{TEXT.loading}</p></main>;
  }

  return (
    <div className="app">
      <Sky />
      <Trees />
      <Snow />
      <CursorTrail />
      <Garland />
      {body}
    </div>
  );
}
