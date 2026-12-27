import qrcode from 'qrcode-generator';

// The empty border a scanner needs, in modules (the small squares).
const BORDER = 4;

/**
 * A text as a QR code. It is drawn here in the browser as one SVG path, so the text, which holds the
 * authenticator's secret, goes nowhere: no image address, no request.
 */
export default function QrCode({ text, label }) {
  const code = qrcode(0, 'M'); // 0: the smallest size that fits
  code.addData(text);
  code.make();

  const count = code.getModuleCount();
  let path = '';
  for (let row = 0; row < count; row += 1) {
    for (let column = 0; column < count; column += 1) {
      if (code.isDark(row, column)) path += `M${column + BORDER} ${row + BORDER}h1v1h-1z`;
    }
  }
  const size = count + 2 * BORDER;
  return (
    <svg className="qr" role="img" aria-label={label} viewBox={`0 0 ${size} ${size}`}>
      <rect width={size} height={size} fill="#ffffff" />
      <path d={path} fill="#000000" shapeRendering="crispEdges" />
    </svg>
  );
}
