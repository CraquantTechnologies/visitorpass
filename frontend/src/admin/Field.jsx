/** A labelled input. Text is taken as typed: no capitals, corrections or spelling marks. */
export default function Field({ label, value, onChange, className, ...input }) {
  return (
    <label className="field">
      {label}
      <input
        type="text"
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        {...input}
        className={className}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

/** A 6-digit code. Spaces, as some apps show them, are left out. */
export function CodeField({ label, value, onChange }) {
  return (
    <Field
      label={label}
      className="code"
      inputMode="numeric"
      autoComplete="one-time-code"
      value={value}
      onChange={(typed) => onChange(typed.replace(/\D/g, '').slice(0, 6))}
    />
  );
}
