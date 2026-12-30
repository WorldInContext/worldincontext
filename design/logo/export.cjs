// Writes the icons of the application for each system, from logo.svg and logo-small.svg.
//
//     node export.cjs            (needs the playwright package and its Chromium)

const { readFileSync, readdirSync, writeFileSync } = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const app = path.join(__dirname, '../../flutter/worldincontext');
const read = (name) => readFileSync(path.join(__dirname, name), 'utf8');
const [logo, small] = [read('logo.svg'), read('logo-small.svg')];

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();

  /** `radius` and `margin` are parts of the size; `zoom` shrinks the drawing, not its background. */
  async function png(size, { radius = 0, margin = 0, zoom = 1, opaque = false } = {}) {
    let svg = size <= 40 ? small : logo;
    if (zoom !== 1) {
      const background = svg.indexOf('/>', svg.indexOf('<rect')) + 2;
      const shift = 512 * (1 - zoom);
      svg = `${svg.slice(0, background)}<g transform="translate(${shift} ${shift}) scale(${zoom})">${svg
        .slice(background)
        .replace('</svg>', '</g></svg>')}`;
    }
    const side = size * (1 - 2 * margin);
    await page.setViewportSize({ width: size, height: size });
    await page.setContent(
      `<style>body{margin:${size * margin}px}svg{display:block;width:${side}px;height:${side}px;` +
        `border-radius:${side * radius}px}</style>${svg}`,
    );
    return page.screenshot({ omitBackground: !opaque });
  }
  const write = (file, bytes) => writeFileSync(path.join(app, file), bytes);

  // The systems that cut the corners themselves want a full square.
  const square = { opaque: true };
  const rounded = { radius: 0.22 };

  write('web/favicon.png', await png(32, rounded));
  for (const size of [192, 512]) {
    write(`web/icons/Icon-${size}.png`, await png(size, rounded));
    // Only the middle circle, 80% wide, is sure to be seen.
    write(`web/icons/Icon-maskable-${size}.png`, await png(size, { ...square, zoom: 0.85 }));
  }
  // iOS cuts the corners and refuses transparency.
  write('web/icons/apple-touch-icon.png', await png(180, square));
  const ios = 'ios/Runner/Assets.xcassets/AppIcon.appiconset';
  for (const file of readdirSync(path.join(app, ios))) {
    const found = /-([\d.]+)x[\d.]+@(\d)x\.png$/.exec(file);
    if (found) write(`${ios}/${file}`, await png(Math.round(found[1] * found[2]), square));
  }
  for (const size of [16, 32, 64, 128, 256, 512, 1024]) {
    write(
      `macos/Runner/Assets.xcassets/AppIcon.appiconset/app_icon_${size}.png`,
      await png(size, { ...rounded, margin: size < 64 ? 0 : 0.0975 }),
    );
  }
  for (const [density, size] of [['m', 48], ['h', 72], ['xh', 96], ['xxh', 144], ['xxxh', 192]]) {
    write(`android/app/src/main/res/mipmap-${density}dpi/ic_launcher.png`, await png(size, rounded));
  }

  // An .ico is a list of PNG files after a table of their sizes and places.
  const sizes = [16, 24, 32, 48, 64, 128, 256];
  const images = [];
  for (const size of sizes) images.push(await png(size, rounded));
  const table = Buffer.alloc(6 + 16 * sizes.length);
  table.writeUInt16LE(1, 2);
  table.writeUInt16LE(sizes.length, 4);
  let offset = table.length;
  sizes.forEach((size, index) => {
    const entry = 6 + 16 * index;
    table.writeUInt8(size % 256, entry); // 0 means 256
    table.writeUInt8(size % 256, entry + 1);
    table.writeUInt16LE(1, entry + 4);
    table.writeUInt16LE(32, entry + 6);
    table.writeUInt32LE(images[index].length, entry + 8);
    table.writeUInt32LE(offset, entry + 12);
    offset += images[index].length;
  });
  write('windows/runner/resources/app_icon.ico', Buffer.concat([table, ...images]));

  writeFileSync(path.join(__dirname, 'logo-1024.png'), await png(1024, square));
  await browser.close();
})();
