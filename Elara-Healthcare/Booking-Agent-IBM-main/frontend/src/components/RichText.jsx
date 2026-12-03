// Renders **bold** from the assistant's replies. Everything else stays plain
// text (React escapes it), so nothing the model or a user writes can inject HTML.
export default function RichText({ text }) {
  const parts = String(text ?? '').split(/(\*\*[^*\n]+\*\*)/g);
  return (
    <>
      {parts.map((part, i) =>
        part.length > 4 && part.startsWith('**') && part.endsWith('**') ? (
          <strong key={i}>{part.slice(2, -2)}</strong>
        ) : (
          <span key={i}>{part}</span>
        )
      )}
    </>
  );
}
