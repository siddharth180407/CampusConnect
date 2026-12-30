import { useCallback, useEffect, useMemo, useState } from 'react';

const configuredApiBase = import.meta.env.VITE_API_BASE_URL?.trim();
const API_BASE = (configuredApiBase || (import.meta.env.PROD ? '' : 'http://localhost:5000')).replace(/\/$/, '');
const roleLabel = (role) => role === 'organizer' ? 'Organizer' : 'Student';
const matchesRole = (userRole, role) => {
  const value = (userRole || '').toLowerCase();
  return role === 'student' ? value === 'student' || value === 'attendee' : value === role;
};

async function api(path, options = {}) {
  if (!API_BASE) throw new Error('VITE_API_BASE_URL is missing. Set it to the HTTPS URL of the Flask service.');
  if (import.meta.env.PROD && !API_BASE.startsWith('https://')) {
    throw new Error('The production API URL must use HTTPS.');
  }
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: { ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
    });
  } catch {
    throw new Error(`Could not reach the API at ${API_BASE}. Check that the Flask service is running.`);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}

function Icon({ name, size = 19 }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true };
  const paths = {
    cap: <><path d="m2 9 10-5 10 5-10 5L2 9Z"/><path d="M6 11v5c3.4 2.4 8.6 2.4 12 0v-5M22 9v6"/></>,
    search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></>,
    users: <><path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="10" cy="7" r="4"/><path d="M20 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/></>,
    calendar: <><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/></>,
    check: <><path d="m5 12 4 4L19 6"/></>,
    plus: <><path d="M12 5v14M5 12h14"/></>,
    close: <><path d="m18 6-12 12M6 6l12 12"/></>,
    edit: <><path d="m15 5 4 4M4 20l4-.8L19 8a2.8 2.8 0 0 0-4-4L4 15v5Z"/></>,
    trash: <><path d="M3 6h18M8 6V4h8v2m3 0-1 14H6L5 6m4 4v6m6-6v6"/></>,
    refresh: <><path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.5 9a7 7 0 0 1 12-2L20 12M4 12l2.5 5a7 7 0 0 0 12-2"/></>,
    arrow: <><path d="M5 12h14m-7-7 7 7-7 7"/></>,
  };
  return <svg {...common}>{paths[name] || paths.calendar}</svg>;
}

function App() {
  const [users, setUsers] = useState([]);
  const [events, setEvents] = useState([]);
  const [myRegistrations, setMyRegistrations] = useState([]);
  const [attendees, setAttendees] = useState([]);
  const [role, setRole] = useState(() => localStorage.getItem('cc-role') || 'student');
  const [activeIds, setActiveIds] = useState(() => JSON.parse(localStorage.getItem('cc-active-users') || '{}'));
  const [tab, setTab] = useState('browse');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [eventForm, setEventForm] = useState(null);
  const [selectedEvent, setSelectedEvent] = useState(null);

  const roleUsers = useMemo(() => users.filter((user) => matchesRole(user.role, role)), [users, role]);
  const activeUser = roleUsers.find((user) => user.id === activeIds[role]) || roleUsers[0] || null;

  const load = useCallback(async (quiet = false) => {
    if (quiet) setRefreshing(true); else setLoading(true);
    try {
      const [nextUsers, nextEvents] = await Promise.all([api('/api/users'), api('/api/events')]);
      setUsers(nextUsers);
      setEvents(nextEvents);
      setError('');
      const savedRoleIds = JSON.parse(localStorage.getItem('cc-active-users') || '{}');
      const selected = nextUsers.find((u) => matchesRole(u.role, role) && u.id === savedRoleIds[role])
        || nextUsers.find((u) => matchesRole(u.role, role));
      if (selected && savedRoleIds[role] !== selected.id) {
        const updated = { ...savedRoleIds, [role]: selected.id };
        localStorage.setItem('cc-active-users', JSON.stringify(updated));
        setActiveIds(updated);
      }
      if (role === 'student' && selected) {
        setMyRegistrations(await api(`/api/me/registrations?user_id=${encodeURIComponent(selected.id)}`));
      } else {
        setMyRegistrations([]);
      }
    } catch (err) {
      setError(err.message || 'Could not load CampusConnect data.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [role]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const timer = window.setInterval(() => load(true), 12000);
    return () => window.clearInterval(timer);
  }, [load]);
  useEffect(() => {
    if (!notice) return undefined;
    const timer = window.setTimeout(() => setNotice(''), 3200);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const chooseRole = (nextRole) => {
    setRole(nextRole);
    localStorage.setItem('cc-role', nextRole);
    setTab('browse');
    setSelectedEvent(null);
    setError('');
  };

  const chooseUser = (id) => {
    const updated = { ...activeIds, [role]: id };
    setActiveIds(updated);
    localStorage.setItem('cc-active-users', JSON.stringify(updated));
    load(true);
  };

  const runAction = async (key, action, message) => {
    setBusy(key);
    setError('');
    try {
      await action();
      await load(true);
      if (message) setNotice(message);
    } catch (err) {
      setError(err.message || 'The request failed. Please try again.');
    } finally {
      setBusy('');
    }
  };

  const register = (event) => runAction(`register-${event.id}`, () => api('/api/registrations', {
    method: 'POST', body: JSON.stringify({ user_id: activeUser.id, event_id: event.id }),
  }), `You're registered for ${event.title}.`);

  const deregister = (event) => runAction(`cancel-${event.id}`, () => api(`/api/registrations/${event.id}/${activeUser.id}`, { method: 'DELETE' }), `Registration for ${event.title} cancelled.`);

  const saveEvent = async (form) => {
    setBusy('event-save'); setError('');
    try {
      const editing = Boolean(form.id);
      const path = editing ? `/api/events/${form.id}` : '/api/events';
      await api(path, { method: editing ? 'PATCH' : 'POST', body: JSON.stringify({ title: form.title, capacity: Number(form.capacity), status: form.status, organizer_id: activeUser.id }) });
      setEventForm(null);
      await load(true);
      setNotice(editing ? 'Event updated.' : 'Event published.');
    } catch (err) { setError(err.message || 'Could not save this event.'); }
    finally { setBusy(''); }
  };

  const changeStatus = (event, status) => runAction(`status-${event.id}`, () => api(`/api/events/${event.id}`, {
    method: 'PATCH', body: JSON.stringify({ organizer_id: activeUser.id, status }),
  }), status === 'closed' ? 'Registration closed.' : 'Event reopened.');

  const removeEvent = (event) => {
    if (!window.confirm(`Delete “${event.title}” and all of its registrations?`)) return;
    runAction(`delete-${event.id}`, () => api(`/api/events/${event.id}?organizer_id=${encodeURIComponent(activeUser.id)}`, { method: 'DELETE' }), 'Event deleted.');
  };

  const viewAttendees = async (event) => {
    setSelectedEvent(event); setAttendees([]); setBusy(`attendees-${event.id}`); setError('');
    try {
      const data = await api(`/api/events/${event.id}/registrations?organizer_id=${encodeURIComponent(activeUser.id)}`);
      setAttendees(data);
    } catch (err) { setError(err.message || 'Could not load registered students.'); }
    finally { setBusy(''); }
  };

  const registeredIds = new Set(myRegistrations.map((registration) => registration.event_id));
  const visibleEvents = events.filter((event) => {
    if (role === 'organizer' && event.organizer_id !== activeUser?.id) return false;
    if (role === 'student' && tab === 'registered' && !registeredIds.has(event.id)) return false;
    return event.title.toLowerCase().includes(search.toLowerCase());
  });
  const openEvents = events.filter((event) => ['upcoming', 'open', 'published'].includes((event.status || '').toLowerCase()));
  const totalRegistrations = events.reduce((total, event) => total + Number(event.registration_count || 0), 0);
  const displayName = activeUser?.email?.split('@')[0]?.replace(/[._-]+/g, ' ') || 'Select a user';

  return <div className="app-shell">
    <header className="topbar">
      <a className="brand" href="#top" aria-label="CampusConnect home"><span className="brand-mark"><Icon name="cap" size={22} /></span><span><b>CampusConnect</b><small>University Event Hub</small></span></a>
      <div className="header-controls">
        <span className="user-chip"><span className="user-dot">{displayName.slice(0, 1).toUpperCase()}</span><span>{displayName} · {roleLabel(role)}</span></span>
        <label className="role-label">Role
          <select aria-label="Switch active role" value={role} onChange={(event) => chooseRole(event.target.value)}><option value="student">Student</option><option value="organizer">Organizer</option></select>
        </label>
        <label className="identity-label"><span className="sr-only">Choose {roleLabel(role)} profile</span>
          <select value={activeUser?.id || ''} onChange={(event) => chooseUser(event.target.value)} disabled={!roleUsers.length}>
            {!roleUsers.length && <option value="">No {roleLabel(role).toLowerCase()} profiles</option>}
            {roleUsers.map((user) => <option key={user.id} value={user.id}>{user.email}</option>)}
          </select>
        </label>
      </div>
    </header>

    <main id="top" className="main-content">
      <section className="page-heading">
        <div><p className="eyebrow">CAMPUSCONNECT · EVENT HUB</p><h1>{role === 'student' ? 'Student Event Discovery' : 'Organizer Workspace'}</h1><p className="subheading">{role === 'student' ? 'Browse campus events, see live seat availability, and manage your registrations.' : 'Manage your campus events and keep track of student registrations.'}</p></div>
        <div className="heading-actions">
          {role === 'student' ? <div className="tabs" role="tablist" aria-label="Student event views">
            <button className={tab === 'browse' ? 'tab active' : 'tab'} onClick={() => setTab('browse')}>Browse events</button>
            <button className={tab === 'registered' ? 'tab active' : 'tab'} onClick={() => setTab('registered')}>My registrations <span className="tab-count">{myRegistrations.length}</span></button>
          </div> : <button className="button primary" onClick={() => setEventForm({ title: '', capacity: 50, status: 'open' })}><Icon name="plus" size={18} /> Create event</button>}
          <button className="icon-button refresh-button" onClick={() => load(true)} disabled={refreshing} title="Refresh event data" aria-label="Refresh event data"><Icon name="refresh" size={18} /></button>
        </div>
      </section>

      {error && <div className="alert error-alert" role="alert"><span>{error}</span><button aria-label="Dismiss error" onClick={() => setError('')}><Icon name="close" size={17} /></button></div>}
      {notice && <div className="toast" role="status"><span className="toast-check"><Icon name="check" size={16} /></span>{notice}</div>}

      {!activeUser && !loading ? <section className="empty-state setup-state"><span className="empty-icon"><Icon name="users" size={25} /></span><h2>No {roleLabel(role).toLowerCase()} profiles found</h2><p>Add a user with role <code>{role}</code> to the existing Supabase <code>users</code> table, then refresh.</p></section> : <>
        <section className="stats-grid" aria-label="Event summary">
          <Stat icon="calendar" label={role === 'student' ? 'Available events' : 'Your events'} value={role === 'student' ? openEvents.length : events.filter((event) => event.organizer_id === activeUser?.id).length} detail={role === 'student' ? 'Open for registration' : 'Managed by this organizer'} />
          <Stat icon="check" label={role === 'student' ? 'Your registrations' : 'Open events'} value={role === 'student' ? myRegistrations.length : events.filter((event) => event.organizer_id === activeUser?.id && ['upcoming', 'open', 'published'].includes((event.status || '').toLowerCase())).length} detail={role === 'student' ? 'Seats currently reserved' : 'Accepting registrations'} />
          <Stat icon="users" label="Total registrations" value={role === 'student' ? totalRegistrations : events.filter((event) => event.organizer_id === activeUser?.id).reduce((sum, event) => sum + Number(event.registration_count || 0), 0)} detail={role === 'student' ? 'Across campus events' : 'Across your events'} />
        </section>

        <section className="toolbar"><label className="search-box"><Icon name="search" size={19} /><input type="search" placeholder="Search events by name…" value={search} onChange={(event) => setSearch(event.target.value)} /></label><span className="result-label">{visibleEvents.length} {visibleEvents.length === 1 ? 'event' : 'events'}</span></section>

        {loading ? <div className="loading-grid" aria-label="Loading events"><div /><div /><div /></div> : visibleEvents.length ? <section className="event-grid">
          {visibleEvents.map((event) => <EventCard key={event.id} event={event} role={role} registered={registeredIds.has(event.id)} busy={busy} onRegister={register} onDeregister={deregister} onEdit={() => setEventForm({ ...event })} onDelete={removeEvent} onStatus={changeStatus} onAttendees={viewAttendees} />)}
        </section> : <section className="empty-state"><span className="empty-icon"><Icon name={role === 'student' && tab === 'registered' ? 'check' : 'calendar'} size={25} /></span><h2>{role === 'student' && tab === 'registered' ? 'No registrations yet' : search ? 'No matching events' : role === 'organizer' ? 'No events created yet' : 'No events to show'}</h2><p>{role === 'student' && tab === 'registered' ? 'Events you register for will appear here.' : role === 'organizer' ? 'Create an event to start welcoming students.' : 'Try a different search or check back soon.'}</p>{role === 'organizer' && !search && <button className="button primary" onClick={() => setEventForm({ title: '', capacity: 50, status: 'open' })}><Icon name="plus" size={18} /> Create event</button>}</section>}
      </>}
    </main>

    <footer className="footer"><span>CampusConnect Academic Event Platform</span><span className="live-indicator"><i /> Data refreshes automatically every 12 seconds</span></footer>

    {eventForm && <EventDialog event={eventForm} busy={busy === 'event-save'} onClose={() => setEventForm(null)} onSave={saveEvent} />}
    {selectedEvent && <AttendeeDialog event={selectedEvent} attendees={attendees} loading={busy === `attendees-${selectedEvent.id}`} onClose={() => setSelectedEvent(null)} />}
  </div>;
}

function Stat({ icon, label, value, detail }) {
  return <article className="stat-card"><div className="stat-top"><span>{label}</span><span className="stat-icon"><Icon name={icon} size={19} /></span></div><strong>{value}</strong><p>{detail}</p></article>;
}

function EventCard({ event, role, registered, busy, onRegister, onDeregister, onEdit, onDelete, onStatus, onAttendees }) {
  const count = Number(event.registration_count || 0);
  const capacity = Number(event.capacity || 0);
  const full = capacity > 0 && count >= capacity;
  const status = (event.status || 'upcoming').toLowerCase();
  const open = ['upcoming', 'open', 'published'].includes(status) && !full;
  const isBusy = busy === `register-${event.id}` || busy === `cancel-${event.id}`;
  return <article className="event-card">
    <div className={`event-visual visual-${Math.abs([...event.id].reduce((sum, char) => sum + char.charCodeAt(0), 0)) % 5}`}><span className="visual-glyph"><Icon name="calendar" size={31} /></span><span className={`status-pill ${open ? 'status-open' : status === 'completed' ? 'status-completed' : 'status-closed'}`}>{full ? 'Full' : status}</span></div>
    <div className="event-body"><div className="event-kicker"><span><Icon name="cap" size={15} /> Campus event</span><span className="event-short-id">{event.id.slice(0, 8)}</span></div><h2>{event.title}</h2><p className="event-organizer">{role === 'organizer' ? 'Your event' : `Organizer · ${event.organizer?.email || 'Campus organizer'}`}</p>
      <div className="seat-block"><div className="seat-label"><span>Registered</span><strong>{count} <i>/</i> {capacity}</strong></div><div className="seat-track"><span style={{ width: `${capacity ? Math.min(100, (count / capacity) * 100) : 0}%` }} /></div><span className="seat-remaining">{Math.max(0, capacity - count)} seats available</span></div>
    </div>
    <div className="event-footer">{role === 'student' ? <><span className="registered-count"><Icon name="users" size={17} /> {count} registered</span>{registered ? <button className="button registered-button" onClick={() => onDeregister(event)} disabled={isBusy}>{isBusy ? 'Saving…' : <><Icon name="check" size={17} /> Cancel registration</>}</button> : <button className="button primary" onClick={() => onRegister(event)} disabled={!open || isBusy}>{isBusy ? 'Saving…' : open ? 'Register now' : full ? 'Event full' : 'Registration closed'}</button>}</> : <><button className="text-action" onClick={() => onAttendees(event)} disabled={busy === `attendees-${event.id}`}><Icon name="users" size={17} /> {busy === `attendees-${event.id}` ? 'Loading…' : `View students (${count})`}</button><div className="organizer-actions"><button className="icon-button" title="Edit event" aria-label={`Edit ${event.title}`} onClick={onEdit}><Icon name="edit" size={17} /></button>{status === 'closed' ? <button className="icon-button" title="Reopen registrations" aria-label="Reopen registrations" onClick={() => onStatus(event, 'open')}><Icon name="refresh" size={17} /></button> : <button className="icon-button" title="Close registrations" aria-label="Close registrations" onClick={() => onStatus(event, 'closed')}><Icon name="close" size={17} /></button>}<button className="icon-button danger-icon" title="Delete event" aria-label={`Delete ${event.title}`} onClick={() => onDelete(event)}><Icon name="trash" size={17} /></button></div></>}</div>
  </article>;
}

function EventDialog({ event, busy, onClose, onSave }) {
  const [title, setTitle] = useState(event.title || '');
  const [capacity, setCapacity] = useState(event.capacity || 50);
  const [status, setStatus] = useState(event.status || 'open');
  const submit = (e) => { e.preventDefault(); onSave({ ...event, title: title.trim(), capacity, status }); };
  return <div className="modal-scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}><section className="dialog" role="dialog" aria-modal="true" aria-labelledby="event-dialog-heading"><div className="dialog-heading"><div><p className="eyebrow">EVENT DETAILS</p><h2 id="event-dialog-heading">{event.id ? 'Edit event' : 'Create an event'}</h2></div><button className="icon-button" aria-label="Close dialog" onClick={onClose}><Icon name="close" /></button></div><form onSubmit={submit}><label className="form-field">Event title<input required maxLength="160" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Student research showcase" /></label><label className="form-field">Seat capacity<input required type="number" min="1" step="1" value={capacity} onChange={(e) => setCapacity(e.target.value)} /></label>{event.id && <label className="form-field">Registration status<select value={status} onChange={(e) => setStatus(e.target.value)}><option value="open">Open</option><option value="closed">Closed</option><option value="completed">Completed</option></select></label>}<p className="schema-note">These fields are saved to the existing events table.</p><div className="dialog-actions"><button type="button" className="button secondary" onClick={onClose}>Cancel</button><button type="submit" className="button primary" disabled={busy}>{busy ? 'Saving…' : event.id ? 'Save changes' : 'Publish event'}</button></div></form></section></div>;
}

function AttendeeDialog({ event, attendees, loading, onClose }) {
  return <div className="modal-scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}><section className="dialog attendee-dialog" role="dialog" aria-modal="true" aria-labelledby="attendee-dialog-heading"><div className="dialog-heading"><div><p className="eyebrow">EVENT REGISTRATIONS</p><h2 id="attendee-dialog-heading">{event.title}</h2><p className="dialog-subtitle">{loading ? 'Loading student list…' : `${attendees.length} ${attendees.length === 1 ? 'student' : 'students'} registered`}</p></div><button className="icon-button" aria-label="Close dialog" onClick={onClose}><Icon name="close" /></button></div>{loading ? <div className="dialog-loading"><span className="spinner" />Loading registrations…</div> : attendees.length ? <div className="attendee-list">{attendees.map((registration) => <div className="attendee-row" key={registration.id}><span className="avatar">{(registration.user?.email || '?').slice(0, 1).toUpperCase()}</span><span className="attendee-info"><b>{registration.user?.email || 'Student account'}</b><small>Registered {registration.created_at ? new Date(registration.created_at).toLocaleString() : 'recently'}</small></span><span className="attendee-tag">Student</span></div>)}</div> : <div className="empty-attendees"><span className="empty-icon"><Icon name="users" /></span><p>No students have registered yet.</p></div>}</section></div>;
}

export default App;
