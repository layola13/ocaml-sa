// Fetch thin adapter (muse 113346): bind xiaohuoche's sa_fetch_*
// transport (113113: sa_fetch_start(url,url_len,body,body_len)
// -> handle>0, sa_fetch_read(h,buf,cap) -> bytes/0 EOF suspending,
// sa_fetch_close(h) -> abort, failures throw named SA_FETCH_*)
// under the canonical frontend names the WASM actually imports,
// translating shape, per docs/JSPI-ENTRY-EXTERN-RULING.md:
//
//   ocaml_sa_fetch_start(&url,url_len,&headers,headers_len,
//                        &body,body_len,&out) -> errno
//     parks until response headers; out[0]=handle, out[1]=
//     http_status. The headers blob ("name: value\n" lines, the
//     stdlib/unix.ml fetch_start surface) is parsed here and
//     forwarded as a fifth argument object to sa_fetch_start.
//     A transport that cannot take it (arity < 5, the current
//     xiaohuoche shape, which injects Authorization host-side via
//     options.fetchTransport) refuses a non-empty headers blob
//     with ENOSYS instead of silently dropping it; empty blob
//     works over either shape. Host-side apiKey injection and
//     frontend headers coexist once the transport consumes the
//     fifth argument.
//   ocaml_sa_fetch_read(handle,&buf,cap) -> bytes / 0 EOF / -errno
//   ocaml_sa_fetch_close(handle,abort) -> 0 / -errno
//     abort=1 cancels an in-flight body, abort=0 clean close;
//     sa_fetch_close releases either way, so both reach it.
//
// Transport failures never throw across into SA: SA_FETCH_HTTP
// lands its status in out[1] with handle -1 and errno EIO (the
// body is not readable through sa_fetch_* after that throw, so
// no fake handle is minted), SA_FETCH_FAILED -> EIO,
// SA_FETCH_UNAVAILABLE -> ENOSYS, SA_FETCH_BAD_HANDLE -> EBADF
// (negated on read/close). Unknown throw shapes map to EIO with
// the original kept on the adapter's lastError for host-side
// diagnosis, never rethrown into the guest.
//
// Success http_status (xiaohuoche 113401, glue head 45f5e70):
// api.fetchTransport() returns {sa_fetch_start, sa_fetch_read,
// sa_fetch_close, sa_fetch_status}; sa_fetch_status(handle) is
// synchronous, takes the BigInt handle and returns
// BigInt(http_status), throwing SA_FETCH_BAD_HANDLE for an
// unknown handle. The handle is deleted by sa_fetch_close, so
// the adapter reads status immediately after a successful start
// and writes it to out[1]. A transport without sa_fetch_status
// (older shape), a throwing lookup, or an implausible value
// leaves out[1] = 0 = unreported (never a fake 200) and keeps
// the live handle; the failure is kept on lastError.
//
// Guest pointers are untrusted like host.mjs: out-of-range
// ptr/len throws RangeError loud (host/guest bug), it is not
// dressed up as a transport errno. All three externs are async:
// under JSPI they are wrapped WebAssembly.Suspending and only
// reachable under the promising entry.
//
// Pure and node-testable: memory is a () -> ArrayBuffer getter
// (the buffer detaches on grow, never cache it), transport is
// injected; worker/host wiring passes the real ones.
export const FETCH_EXTERN_NAMES = Object.freeze([
  "ocaml_sa_fetch_start", "ocaml_sa_fetch_read",
  "ocaml_sa_fetch_close",
]);

const EIO = 5n, EBADF = 9n, EINVAL = 22n, ENOSYS = 38n;

function refuse(message) {
  const e = new Error("browser fetch-transport: " + message);
  e.code = "SA_BROWSER_FETCH_TRANSPORT";
  throw e;
}

export function makeFetchExterns(opts) {
  if (!opts || typeof opts !== "object" || Array.isArray(opts))
    refuse("opts must be an object { memory, transport }");
  for (const k of Object.keys(opts))
    if (k !== "memory" && k !== "transport")
      refuse("opts has unknown field " + JSON.stringify(k) +
        "; known: memory, transport");
  const { memory, transport } = opts;
  if (typeof memory !== "function")
    refuse("opts.memory must be a () -> ArrayBuffer function");
  if (!transport || typeof transport !== "object" ||
      Array.isArray(transport))
    refuse("opts.transport must be the sa_fetch_* transport object");
  for (const k of ["sa_fetch_start", "sa_fetch_read",
                   "sa_fetch_close"])
    if (typeof transport[k] !== "function")
      refuse("transport." + k + " is not a function; the adapter " +
        "binds over a complete sa_fetch_* transport or not at all");

  const mem = () => new Uint8Array(memory());
  const checkRange = (ptr, len, what) => {
    const p = Number(ptr), n = Number(len), size = mem().length;
    if (!Number.isSafeInteger(p) || !Number.isSafeInteger(n) ||
        p < 0 || n < 0 || p > size || n > size - p)
      throw new RangeError("fetch-transport " + what +
        ": range ptr=" + String(ptr) + " len=" + String(len) +
        " outside linear memory " + size);
    return [p, n];
  };
  const writeOut = (outPtr, handle, httpStatus) => {
    const [p] = checkRange(outPtr, 16, "out");
    const dv = new DataView(memory());
    dv.setBigInt64(p, handle, true);
    dv.setBigInt64(p + 8, httpStatus, true);
  };
  // "name: value\n" lines -> plain object, names lowercased.
  // Returns null on a malformed line (caller answers EINVAL).
  const parseHeaders = (ptr, len) => {
    const [p, n] = checkRange(ptr, len, "headers");
    if (n === 0) return {};
    const text = new TextDecoder("utf-8")
      .decode(mem().slice(p, p + n));
    const headers = {};
    for (const line of text.split("\n")) {
      if (line === "") continue;
      const colon = line.indexOf(":");
      if (colon <= 0) return null;
      const name = line.slice(0, colon).trim().toLowerCase();
      if (!/^[!#$%&'*+\-.^_`|~0-9a-z]+$/.test(name)) return null;
      headers[name] = line.slice(colon + 1).trim();
    }
    return headers;
  };
  const errnoOf = (e) => {
    switch (e && e.code) {
      case "SA_FETCH_UNAVAILABLE": return ENOSYS;
      case "SA_FETCH_BAD_HANDLE": return EBADF;
      default: return EIO; // SA_FETCH_FAILED / HTTP / unknown
    }
  };

  const externs = {
    lastError: null,
    async ocaml_sa_fetch_start(url, urlLen, headers, headersLen,
                               body, bodyLen, out) {
      checkRange(url, urlLen, "url");
      checkRange(body, bodyLen, "body");
      const parsed = parseHeaders(headers, headersLen);
      if (parsed === null) {
        writeOut(out, -1n, 0n);
        return EINVAL;
      }
      if (Object.keys(parsed).length > 0 &&
          transport.sa_fetch_start.length < 5) {
        // Refuse rather than drop: frontend headers may carry
        // content-type etc. that host-side injection does not
        // know about. ENOSYS names the missing seam exactly.
        writeOut(out, -1n, 0n);
        return ENOSYS;
      }
      let handle;
      try {
        handle = await transport.sa_fetch_start(
          url, urlLen, body, bodyLen, parsed);
      } catch (e) {
        externs.lastError = e;
        const status = e && e.code === "SA_FETCH_HTTP" &&
          Number.isInteger(e.status) ? BigInt(e.status) : 0n;
        writeOut(out, -1n, status);
        return errnoOf(e);
      }
      if (typeof handle !== "bigint" || handle <= 0n) {
        externs.lastError = new Error(
          "sa_fetch_start returned non-positive handle " +
          String(handle));
        writeOut(out, -1n, 0n);
        return EIO;
      }
      // Success http_status via synchronous sa_fetch_status,
      // read now: close deletes the handle (113401). Absent /
      // throwing / implausible status stays 0 = unreported.
      let httpStatus = 0n;
      if (typeof transport.sa_fetch_status === "function") {
        try {
          const st = transport.sa_fetch_status(handle);
          if (typeof st === "bigint" && st >= 100n && st <= 599n)
            httpStatus = st;
          else if (Number.isInteger(st) && st >= 100 && st <= 599)
            httpStatus = BigInt(st);
          else
            externs.lastError = new Error(
              "sa_fetch_status returned implausible http_status " +
              String(st));
        } catch (e) {
          externs.lastError = e;
        }
      }
      writeOut(out, handle, httpStatus);
      return 0n;
    },
    async ocaml_sa_fetch_read(handle, buf, cap) {
      checkRange(buf, cap, "read buf");
      let r;
      try {
        r = await transport.sa_fetch_read(handle, buf, cap);
      } catch (e) {
        externs.lastError = e;
        return -errnoOf(e);
      }
      if (typeof r !== "bigint" || r < 0n || r > BigInt(cap)) {
        externs.lastError = new Error(
          "sa_fetch_read returned " + String(r) +
          " outside 0..cap " + String(cap));
        return -EIO;
      }
      return r;
    },
    async ocaml_sa_fetch_close(handle, abort) {
      if (abort !== 0n && abort !== 1n) return -EINVAL;
      try {
        await transport.sa_fetch_close(handle);
      } catch (e) {
        externs.lastError = e;
        return -errnoOf(e);
      }
      return 0n;
    },
  };
  return externs;
}
