import { useEffect } from 'react';
import { useBlocker } from 'react-router-dom';
import { Confirm } from './overlays.jsx';

/* Asks before leaving a page with unsaved changes, by a link, the back button or closing the tab. */
export default function LeaveGuard({ dirty }) {
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && currentLocation.pathname !== nextLocation.pathname);
  useEffect(() => {
    if (!dirty) return undefined;
    const warn = (event) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  if (blocker.state !== 'blocked') return null;
  return (
    <Confirm title="Leave without saving?" action="Discard changes" icon="info" onConfirm={blocker.proceed} onClose={blocker.reset}>
      Your changes to this inbox are not saved yet.
    </Confirm>
  );
}
