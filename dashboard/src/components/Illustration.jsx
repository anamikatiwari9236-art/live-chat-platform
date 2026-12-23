/* The product's picture: a visitor and an agent, each in a speech bubble with one tight corner. */
const bubble = (x, y, w, h, r, tight) => {
  const [bl, br] = tight === 'left' ? [10, r] : [r, 10];
  return `M${x + r} ${y}h${w - 2 * r}a${r} ${r} 0 0 1 ${r} ${r}v${h - r - br}a${br} ${br} 0 0 1 ${-br} ${br}`
    + `h${-(w - bl - br)}a${bl} ${bl} 0 0 1 ${-bl} ${-bl}v${-(h - r - bl)}a${r} ${r} 0 0 1 ${r} ${-r}z`;
};
const AGENT = bubble(150, 22, 216, 196, 52, 'right');
const VISITOR = bubble(18, 116, 150, 138, 42, 'left');

export default function Illustration({ className }) {
  return (
    <svg className={className} viewBox="0 0 420 290" aria-hidden="true">
      <defs>
        <clipPath id="agent-clip"><path d={AGENT} /></clipPath>
        <clipPath id="visitor-clip"><path d={VISITOR} /></clipPath>
      </defs>
      <circle cx="388" cy="52" r="18" fill="#ffc861" /><circle cx="132" cy="42" r="9" fill="#ff8a65" /><circle cx="196" cy="262" r="7" fill="#8f86ec" />

      <path d={AGENT} fill="#12a594" />
      <g clipPath="url(#agent-clip)">
        <path d="M176 232c4-46 38-62 82-62s78 16 82 62z" fill="#ffe0a3" />
        <path d="M240 150h36v30a18 18 0 0 1-36 0z" fill="#b97750" />
        <circle cx="258" cy="116" r="38" fill="#cf8d63" />
        <path d="M218 118c-6-40 14-60 42-60 30 0 46 22 38 58-4-16-12-26-24-30-14 8-36 10-46 8-4 6-8 14-10 24z" fill="#33211c" />
        <path d="M214 116a44 44 0 0 1 88 0" fill="none" stroke="#fff" strokeWidth="7" />
        <rect x="206" y="106" width="16" height="28" rx="8" fill="#083d3f" /><rect x="294" y="106" width="16" height="28" rx="8" fill="#083d3f" />
        <path d="M302 132c0 14-12 20-26 20" fill="none" stroke="#083d3f" strokeWidth="4" strokeLinecap="round" /><circle cx="274" cy="152" r="5" fill="#083d3f" />
        <circle cx="245" cy="116" r="3.6" fill="#33211c" /><circle cx="271" cy="116" r="3.6" fill="#33211c" />
        <path d="M246 130c7 8 17 8 24 0" fill="none" stroke="#33211c" strokeWidth="3.4" strokeLinecap="round" />
      </g>

      <path d={VISITOR} fill="#ff9d7a" />
      <g clipPath="url(#visitor-clip)">
        <path d="M58 256c-8-60 2-108 36-108s46 46 38 108z" fill="#5b2f22" />
        <path d="M40 262c2-32 24-46 54-46s52 14 54 46z" fill="#6f66d9" />
        <path d="M82 200h24v20a12 12 0 0 1-24 0z" fill="#e3a27c" />
        <circle cx="94" cy="184" r="27" fill="#f6bd98" />
        <path d="M66 186c-2-26 10-36 28-36 20 0 32 12 28 36-6-12-12-18-20-22-10 8-26 12-36 22z" fill="#5b2f22" />
        <circle cx="85" cy="187" r="2.8" fill="#3a1c14" /><circle cx="104" cy="187" r="2.8" fill="#3a1c14" />
        <path d="M86 197c5 6 12 6 17 0" fill="none" stroke="#3a1c14" strokeWidth="2.8" strokeLinecap="round" />
      </g>

      <path d={bubble(296, 188, 114, 62, 22, 'right')} fill="#fff" />
      <path d="M318 211h68M318 227h42" stroke="#12a594" strokeWidth="8" strokeLinecap="round" />
      <path d={bubble(36, 60, 92, 48, 20, 'left')} fill="#fff" />
      <circle cx="62" cy="84" r="6" fill="#ff8a65" /><circle cx="82" cy="84" r="6" fill="#ff8a65" /><circle cx="102" cy="84" r="6" fill="#ffc9b5" />
    </svg>
  );
}
