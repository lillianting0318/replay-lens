import { useEffect, useState } from 'react';
import { SessionList } from './components/SessionList';
import { SessionPage } from './components/SessionPage';

// Tiny hash router: #/ = list, #/sessions/<uuid> = one session. No extra library needed.
function useHash() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const onChange = () => setHash(location.hash);
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return hash;
}

export default function App() {
  const hash = useHash();
  const match = hash.match(/^#\/sessions\/([0-9a-f-]{36})$/);
  return (
    <main>
      <header>
        <a href="#/" className="brand">ReplayLens</a>
      </header>
      {match ? <SessionPage id={match[1]} /> : <SessionList />}
    </main>
  );
}
