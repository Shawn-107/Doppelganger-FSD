import Icon from './Icon';

/** Shown to a signed-in user in place of the dashboard until there is account data to display. */
export default function StatusPanel({ status, busy, error, onUpload, onSample, onRetry, onSignOut }: {
  status: 'loading' | 'empty' | 'error'; busy: boolean; error: string;
  onUpload: () => void; onSample: () => void; onRetry: () => void; onSignOut: () => void;
}) {
  return <main className="dashboard"><section className="panel status-panel" aria-live="polite">
    <Icon name={status === 'error' ? 'warning' : 'sparkles'} size={44} />
    {status === 'loading' && <><h1>Loading your data…</h1><p>Your twin is getting ready.</p></>}
    {status === 'empty' && <>
      <h1>Your twin has no data yet</h1>
      <p>Upload a bank or UPI CSV to build your dashboard, or explore with synthetic sample data.</p>
      <div className="status-actions">
        <button className="primary-button" disabled={busy} onClick={onUpload}>Upload a CSV</button>
        <button className="secondary-button" disabled={busy} onClick={onSample}>{busy ? 'Loading sample…' : 'Try sample data'}</button>
      </div>
    </>}
    {status === 'error' && <>
      <h1>Could not load your data</h1>
      <p>{error}</p>
      <div className="status-actions">
        <button className="primary-button" onClick={onRetry}>Try again</button>
        <button className="secondary-button" onClick={onSignOut}>Sign out · show demo</button>
      </div>
    </>}
  </section></main>;
}
