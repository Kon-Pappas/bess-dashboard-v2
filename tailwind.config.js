// Ρυθμίσεις για το χτίσιμο του css/tailwind.css (H11, D111). Εκτελείται από τη ρίζα του repo:
//   npx tailwindcss@3.4.17 -c tailwind.config.js -i css/tailwind.in.css -o css/tailwind.css --minify
// Το accent διαβάζεται από το window.ACCENT του index.html (ένα σημείο για το χρώμα, D02).
const fs = require('fs');
const html = fs.readFileSync(__dirname + '/index.html', 'utf8');
const m = html.match(/window\.ACCENT\s*=\s*(\{[^}]*\})/);
if (!m) throw new Error('window.ACCENT δεν βρέθηκε στο index.html');
const ACCENT = Function('return ' + m[1])();

module.exports = {
  content: ['./index.html', './dashboard.js', './data.js'],
  theme: { extend: { colors: { acc: ACCENT } } },
};
