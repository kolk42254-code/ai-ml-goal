/* SiftCV file readers: PDF (pdf.js, loaded only when needed), Word .docx and plain text.
   Files are read inside this browser. Nothing is uploaded anywhere. */
(function (root) {
  'use strict';

  var MAX_BYTES = 10 * 1024 * 1024;
  var MAX_PAGES = 30;
  var pdfjs = null;

  function fail(msg) { var e = new Error(msg); e.userMessage = msg; return e; }
  function ext(name) { var m = /\.([a-z0-9]+)$/i.exec(name || ''); return m ? m[1].toLowerCase() : ''; }

  function toBuffer(file) {
    if (file.arrayBuffer) return file.arrayBuffer();
    return new Promise(function (ok, no) {
      var r = new FileReader();
      r.onload = function () { ok(r.result); };
      r.onerror = function () { no(fail('Could not read ' + file.name + '.')); };
      r.readAsArrayBuffer(file);
    });
  }

  function decodeText(bytes) {
    if (bytes[0] === 0xFF && bytes[1] === 0xFE) return new TextDecoder('utf-16le').decode(bytes);
    if (bytes[0] === 0xFE && bytes[1] === 0xFF) return new TextDecoder('utf-16be').decode(bytes);
    try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes); }
    catch (e) { return new TextDecoder('windows-1252').decode(bytes); }
  }

  // ------------------------------------------------------------------ PDF
  function assetUrl(path) { return new URL(path, root.document ? document.baseURI : 'http://localhost/').href; }

  function loadPdf() {
    if (pdfjs) return pdfjs;
    if (root.location && root.location.protocol === 'file:') {
      return Promise.reject(fail('PDF files can only be read when the app is opened from a web address, not from a file on your computer. Paste the text instead.'));
    }
    pdfjs = import(assetUrl('vendor/pdfjs/pdf.min.js')).then(function (lib) {
      lib.GlobalWorkerOptions.workerSrc = assetUrl('vendor/pdfjs/pdf.worker.min.js');
      return lib;
    });
    pdfjs.catch(function () { pdfjs = null; });
    return pdfjs;
  }

  // Rebuild lines from pdf.js text items.
  function pageText(items) {
    var out = '', lastY = null, lastEnd = null;
    items.forEach(function (it) {
      if (typeof it.str !== 'string') return;
      var x = it.transform[4], y = it.transform[5], h = Math.abs(it.height || it.transform[3] || 10);
      if (lastY !== null && Math.abs(y - lastY) > Math.max(2, h * 0.5)) out += '\n';
      else if (lastEnd !== null && it.str && !/\s$/.test(out) && !/^\s/.test(it.str) && x - lastEnd > h * 0.12) out += ' ';
      out += it.str;
      if (it.hasEOL) { out += '\n'; lastY = null; lastEnd = null; return; }
      lastY = y;
      lastEnd = x + (it.width || 0);
    });
    return out;
  }

  function readPdf(file, onProgress) {
    return Promise.all([loadPdf(), toBuffer(file)]).then(function (r) {
      var task = r[0].getDocument({ data: new Uint8Array(r[1]), disableFontFace: true, useSystemFonts: false, stopAtErrors: false });
      return task.promise.then(function (doc) {
        var n = Math.min(doc.numPages, MAX_PAGES), pages = [], chain = Promise.resolve();
        function one(i) {
          return doc.getPage(i).then(function (page) { return page.getTextContent(); }).then(function (tc) {
            pages.push(pageText(tc.items));
            if (onProgress) onProgress(i / n);
          });
        }
        for (var i = 1; i <= n; i++) chain = chain.then(one.bind(null, i));
        return chain.then(function () {
          try { task.destroy(); } catch (e) { /* freeing memory is optional */ }
          return pages.join('\n\n');
        });
      }, function (err) {
        if (err && err.name === 'PasswordException') throw fail(file.name + ' is protected with a password. Save a copy without the password, or paste the text.');
        throw fail(file.name + ' could not be opened as a PDF. It may be damaged.');
      }).catch(function (err) {
        throw err && err.userMessage ? err : fail(file.name + ' could not be read. Paste the text instead.');
      });
    }, function (err) {
      throw err && err.userMessage ? err : fail('The PDF reader could not load here. Paste the text instead.');
    });
  }

  // ------------------------------------------------------------------ DOCX (a ZIP of XML files)
  function u16(b, o) { return b[o] | (b[o + 1] << 8); }
  function u32(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0; }

  function zipIndex(b) {
    var eocd = -1;
    for (var i = b.length - 22; i >= Math.max(0, b.length - 65557); i--) if (u32(b, i) === 0x06054b50) { eocd = i; break; }
    if (eocd < 0) throw fail('This file is damaged or is not a Word .docx file.');
    var count = u16(b, eocd + 10), off = u32(b, eocd + 16), out = {};
    for (var k = 0; k < count && off + 46 <= b.length; k++) {
      if (u32(b, off) !== 0x02014b50) break;
      var nlen = u16(b, off + 28);
      out[decodeText(b.subarray(off + 46, off + 46 + nlen))] = { method: u16(b, off + 10), size: u32(b, off + 20), local: u32(b, off + 42) };
      off += 46 + nlen + u16(b, off + 30) + u16(b, off + 32);
    }
    return out;
  }

  function zipEntry(b, e) {
    if (u32(b, e.local) !== 0x04034b50) return Promise.reject(fail('This Word file is damaged.'));
    var start = e.local + 30 + u16(b, e.local + 26) + u16(b, e.local + 28);
    var data = b.subarray(start, start + e.size);
    if (e.method === 0) return Promise.resolve(data);
    if (e.method !== 8) return Promise.reject(fail('This Word file uses a format this app cannot read. Save it again, or upload a PDF.'));
    var stream = new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
    return new Response(stream).arrayBuffer().then(function (ab) { return new Uint8Array(ab); });
  }

  var ENT = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };
  function unxml(s) {
    return s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, function (m, g) {
      if (g[0] === '#') { var c = g[1] === 'x' || g[1] === 'X' ? parseInt(g.slice(2), 16) : parseInt(g.slice(1), 10); return c ? String.fromCodePoint(c) : ''; }
      return ENT[g] || m;
    });
  }

  // Paragraph text from WordprocessingML. List paragraphs get a bullet so bullet points survive.
  function docxText(xml) {
    // Text boxes are stored twice (new and old format); keep one copy. Tab stops (w:pos) are not tabs.
    xml = xml.replace(/<mc:Fallback>[\s\S]*?<\/mc:Fallback>/g, '');
    var out = '', m, re = /<w:t(?:\s[^>]*)?>([^<]*)<\/w:t>|<w:(tab|br|cr)\b(?![^>]*w:pos)[^>]*\/>|<\/w:p>|<w:numPr>/g;
    while ((m = re.exec(xml))) {
      if (m[1] !== undefined) out += unxml(m[1]);
      else if (m[2] === 'tab') out += '\t';
      else if (m[2]) out += '\n';
      else if (m[0] === '</w:p>') out += '\n';
      else out += '\u2022 ';
    }
    return out;
  }

  function readDocx(file) {
    if (typeof DecompressionStream === 'undefined') return Promise.reject(fail('This browser cannot open Word files. Update it, upload a PDF, or paste the text.'));
    return toBuffer(file).then(function (buf) {
      var b = new Uint8Array(buf), idx = zipIndex(b);
      if (!idx['word/document.xml']) throw fail(file.name + ' is not a Word .docx file.');
      var names = Object.keys(idx).filter(function (n) { return /^word\/(header|footer)\d*\.xml$/.test(n); }).sort();
      names.push('word/document.xml');
      return Promise.all(names.map(function (n) {
        return zipEntry(b, idx[n]).then(function (x) { return docxText(decodeText(x)); });
      })).then(function (parts) {
        var body = parts.pop();
        return parts.join('\n') + '\n' + body;   // contact details often sit in the header
      });
    });
  }

  // ------------------------------------------------------------------ entry point
  function readFile(file, onProgress) {
    if (!file) return Promise.reject(fail('No file chosen.'));
    if (file.size > MAX_BYTES) return Promise.reject(fail(file.name + ' is larger than 10 MB. Upload a smaller file.'));
    var e = ext(file.name), type = file.type || '', job;
    if (e === 'pdf' || type === 'application/pdf') job = readPdf(file, onProgress);
    else if (e === 'docx' || /officedocument\.wordprocessingml/.test(type)) job = readDocx(file);
    else if (e === 'txt' || e === 'md' || e === 'text' || /^text\/plain/.test(type)) job = toBuffer(file).then(function (buf) { return decodeText(new Uint8Array(buf)); });
    else if (e === 'doc') return Promise.reject(fail(file.name + ' is an old Word .doc file. Save it as .docx or PDF, or paste the text.'));
    else if (/^image\//.test(type) || /^(jpe?g|png|webp|heic|gif)$/.test(e)) return Promise.reject(fail(file.name + ' is a picture. Upload the resume as a PDF or Word file, or paste the text.'));
    else return Promise.reject(fail(file.name + ': this file type is not supported. Use PDF, Word .docx or .txt.'));
    return job.then(function (text) {
      if (String(text).replace(/\s/g, '').length < 40) {
        throw fail(file.name + ' has no readable text. If it is a scanned image, export the resume from Word or Google Docs as a PDF, or paste the text.');
      }
      return text;
    });
  }

  var api = { readFile: readFile, docxText: docxText, pageText: pageText, MAX_BYTES: MAX_BYTES };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.SiftFiles = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
