import Badge from './Badge.jsx';

/** A visitor as a ticket: who it is, a dashed line, then the facts. */
export default function Ticket({ photo, name, company, state, children }) {
  return (
    <div className="ticket">
      {photo}
      <div className="holder">
        <strong>{name}</strong>
        {company && <small>{company}</small>}
        <Badge state={state} />
      </div>
      <dl>{children}</dl>
    </div>
  );
}

/** One fact on the ticket. */
export function TicketFact({ label, children }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
