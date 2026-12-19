// Copies the brand (logo, favicons, colours) into static/brand before a build. The default is the Unformat brand
// in branding/unformat; a deployment names its own folder with FLYP_BRAND_DIR (same file names). See
// branding/README.md.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const source = resolve(process.env.FLYP_BRAND_DIR || resolve(here, '../../../branding/unformat'));
const target = resolve(here, '../static/brand');
if (!existsSync(resolve(source, 'brand.json'))) {
	console.error(`brand.json not found in ${source}`);
	process.exit(1);
}
rmSync(target, { recursive: true, force: true });
mkdirSync(target, { recursive: true });
cpSync(source, target, { recursive: true });
const brand = JSON.parse(readFileSync(resolve(source, 'brand.json'), 'utf8'));
// Colours become CSS variables, so a brand changes the look without touching the code.
writeFileSync(
	resolve(target, 'brand.css'),
	`:root{--brand-primary:${brand.colours.primary};--brand-accent:${brand.colours.accent};}\n`
);
console.log(`brand copied: ${brand.name} / ${brand.product}`);
