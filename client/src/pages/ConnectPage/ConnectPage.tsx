import { useEffect, useRef, useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router';
import { signIn, signInWithLink } from '@/api/lumiApi';
import { ConnectForm } from '@/components/organisms/ConnectForm/ConnectForm';
import { CenteredCard } from '@/components/templates/CenteredCard/CenteredCard';
import { connect, useAppDispatch, useAppSelector } from '@/store/store';
import type { Failure } from '@/types/failure';
import { parseSignInLink, shortAddress, type Connection } from '@/utils/connection';

export function ConnectPage() {
  const dispatch = useAppDispatch();
  const navigate = useNavigate();
  const { address, isSignedIn } = useAppSelector((state) => state.connection);
  const location = useLocation();
  const call = useRef<AbortController>(null);
  const [link] = useState(() => parseSignInLink(location.hash));
  const [linkFailure, setLinkFailure] = useState<Failure | null>(null);
  const isLinkSent = useRef(false);

  useEffect(() => () => call.current?.abort(), []);

  useEffect(() => {
    // The code works once, so it is sent once, even if React runs this effect again.
    if (!link || isLinkSent.current) return;
    isLinkSent.current = true;
    void navigate('/connect', { replace: true }); // Takes the code out of the address bar.
    void signInWithLink(link).then((result) => {
      if ('failure' in result) setLinkFailure(result.failure);
      else dispatch(connect(result.data));
    });
  }, [link, navigate, dispatch]);

  async function handleConnect(connection: Connection) {
    call.current = new AbortController();
    const result = await signIn(connection, call.current.signal);
    if ('failure' in result) return result.failure;
    dispatch(connect(result.data));
    return null;
  }

  if (isSignedIn) {
    const { from } = (location.state ?? {}) as { from?: string };
    return <Navigate to={from ?? '/'} replace />;
  }
  return (
    <CenteredCard title="Connect to Lumi">
      {link && !linkFailure ? (
        <p role="status">Signing in…</p>
      ) : (
        <ConnectForm
          defaultAddress={shortAddress(link?.address ?? address)}
          linkFailure={linkFailure}
          onConnect={handleConnect}
        />
      )}
    </CenteredCard>
  );
}
