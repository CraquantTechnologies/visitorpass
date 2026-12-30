import Icon from '../ui/Icon.jsx';

// The colour and the icon of each state.
const LOOKS = {
  inside: ['ok', 'person'],
  left: ['left', 'leave'],
  forced_out: ['bad', 'leave'],
  approved: ['ok', 'check'],
  approved_from: ['wait', 'clock'],
  pending: ['wait', 'clock'],
  expired: ['wait', 'clock'],
  rejected: ['bad', 'cross'],
  active: ['ok', 'check'],
  off: ['left', 'cross'],
  blocked: ['bad', 'cross'],
};

/** A state as a badge: the words are the children, never only a colour. Any other is plain text. */
export default function Status({ of, children }) {
  if (!(of in LOOKS)) return children;
  const [tone, icon] = LOOKS[of];
  return (
    <span className={`badge ${tone}`}>
      <Icon name={icon} />
      <span>{children}</span>
    </span>
  );
}
