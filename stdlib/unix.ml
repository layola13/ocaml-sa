(* Unix, the subset the backend can carry honestly, shaped by what
   ococ actually uses rather than by a guess at "daily" Unix.

   This file is ours, not vendored official source, and the README
   says so plainly. User code still type-checks against the stock
   4.14.1 unix.cmi, so the signature, the abstract types and the
   diagnostics are the official ones; this unit type-checks on its
   own and its values resolve by name at the use site, exactly like
   the vendored units. That split has one sharp edge, and it governs
   the whole file: constructor tags and record field indices in the
   user's Typedtree come from the stock .cmi, so every type below
   keeps the stock declaration order to the letter, including the
   parts we would rather leave out. The official unix.ml could not
   be vendored whole because it declares some two hundred
   caml_unix_* externals at the top, and an external with no row in
   the primitive table refuses at its declaration -- the unit would
   not compile even for a program that only calls getpid.

   The surface follows a count of ococ's main code (2647 Unix uses,
   about a hundred distinct functions, 2026-12-18), because ococ is
   the real target and SQLite and curl are subprocesses there:
   processes first, then the file metadata family, sockets, select,
   time with a real local zone, and termios as far as raw mode goes.
   What the backend cannot do raises by name at run time when ococ
   mentions it -- nice, the itimers -- so a whole program
   still compiles and the failure lands where the missing exit is actually needed, with a
   sentence saying whose gap it is. Functions ococ never mentions
   and we cannot do (datagrams, itimers, sigprocmask, map_file,
   setuid) are simply absent, and the compiler refuses them with a
   Unix-specific diagnostic instead of a misleading one about
   libraries. Nothing here fakes a result quietly: where an
   adaptation loses something -- socket errors arrive compressed,
   a directory listing is taken at opendir -- the comment at the
   site says what is
   lost, and docs/UNIX-RESULT.md collects the list.

   Every sa_std exit under this file was probed first
   (test/unix_probes/, run as nobody so permission readings mean
   something). Bear's fc548aa brought the descriptor batch this
   file now stands on -- a real pipe, dup2, fcntl, the stat family,
   access, fchmod, umask, mkfifo that is no longer chdir, the kernel
   signal mask, exit_group, and no SIGPIPE ignore at startup. Two
   neighbours still lie quietly: read_link truncates at 512 bytes
   without saying so, and canonicalize hands a broken link back
   unchanged with status 0. *)

(* The raw layer, SA wrappers in bin/main.ml. The fs family returns
   a real errno; the net and process families only compress to
   small status codes, and the mapping back happens here, in
   context, where it can be read. *)
external raw_read : int -> bytes -> int -> int -> int = "ocaml_sa_raw_read"
external raw_write : int -> bytes -> int -> int -> int = "ocaml_sa_raw_write"
external raw_close : int -> int = "ocaml_sa_raw_close"
external raw_open : string -> int -> int -> int -> int * int = "ocaml_sa_raw_open"
external raw_seek : int -> int -> int -> int * int = "ocaml_sa_raw_seek"
external raw_unlink : string -> int = "ocaml_sa_raw_unlink"
external raw_rmdir : string -> int = "ocaml_sa_raw_rmdir"
external raw_mkdir : string -> int -> int = "ocaml_sa_raw_mkdir"
external raw_rename : string -> string -> int = "ocaml_sa_raw_rename"
external raw_chdir : string -> int = "ocaml_sa_raw_chdir"
external raw_readdir : string -> string array * int = "ocaml_sa_raw_readdir"
external raw_getcwd : unit -> string = "ocaml_sa_raw_getcwd"
external raw_exit : int -> 'a = "ocaml_sa_raw_exit"
external u_stat : int -> string -> int array * int = "ocaml_sa_u_stat"
external u_fstat : int -> int array * int = "ocaml_sa_u_fstat"
external u_pipe : int -> int array = "ocaml_sa_u_pipe"
external u_dup2 : int -> int -> int -> int = "ocaml_sa_u_dup2"
external u_fcntl : int -> int -> int -> int = "ocaml_sa_u_fcntl"
external u_umask : int -> int = "ocaml_sa_u_umask"
external u_access : string -> int -> int = "ocaml_sa_u_access"
external u_fchmod : int -> int -> int = "ocaml_sa_u_fchmod"
external u_mkfifo : string -> int -> int = "ocaml_sa_u_mkfifo"
external u_path_str : int -> string -> string * int = "ocaml_sa_u_path_str"
external u_link2 : int -> string -> string -> int = "ocaml_sa_u_link2"
external u_chmod : string -> int -> int = "ocaml_sa_u_chmod"
external u_chown : string -> int -> int -> int = "ocaml_sa_u_chown"
external u_fchown : int -> int -> int -> int = "ocaml_sa_u_fchown"
external u_set_times : string -> int -> int -> int = "ocaml_sa_u_set_times"
external u_ftruncate : int -> int -> int = "ocaml_sa_u_ftruncate"
external u_fsync : int -> int = "ocaml_sa_u_fsync"
external u_chroot : string -> int = "ocaml_sa_u_chroot"
external u_dup_raw : int -> int = "ocaml_sa_u_dup"

(* The backend's dup leaves a stale errno behind on failure -- a
   descriptor that is not open came back ESPIPE, inherited from a
   channel seek at startup, where stock says EBADF. Dup itself can
   only fail EBADF or EMFILE, so anything else is the stale one. *)
let u_dup fd =
  let d = u_dup_raw fd in
  if d >= 0 || d = -24 then d else -9
external u_isatty : int -> int = "ocaml_sa_u_isatty"
external u_pair : unit -> int array = "ocaml_sa_u_pair"
external u_nonblock : int -> int -> int = "ocaml_sa_u_nonblock"
external u_shutdown : int -> int -> int = "ocaml_sa_u_shutdown"
external u_sleep_ns : int -> int = "ocaml_sa_u_sleep_ns"
external u_now_ns : unit -> int = "ocaml_sa_u_now_ns"
external u_ids : unit -> int array = "ocaml_sa_u_ids"
external u_raw_enter : int -> int array = "ocaml_sa_u_raw_enter"
external u_raw_leave : int -> int = "ocaml_sa_u_raw_leave"
external u_env_set : string -> string -> int = "ocaml_sa_u_env_set"
external u_term_restore_install : string -> int
  = "ocaml_sa_u_term_restore_install"
external u_term_restore_set_active : int -> int
  = "ocaml_sa_u_term_restore_set_active"
external u_env_unset : string -> int = "ocaml_sa_u_env_unset"
external u_spawn : string array -> string -> int -> int array = "ocaml_sa_u_spawn"
external u_execve : string -> string array -> string array -> int -> int
  = "ocaml_sa_u_execve"
external u_fork : unit -> int = "ocaml_sa_u_fork"
external thr_after_fork_child : unit -> unit = "ocaml_sa_thr_after_fork_child"
external u_waitpid : int -> int -> int array = "ocaml_sa_u_waitpid"
external u_kill : int -> int -> int = "ocaml_sa_u_kill"
external u_lockf : int -> int -> int -> int = "ocaml_sa_u_lockf"
external u_session : int -> int -> int -> int = "ocaml_sa_u_session"
external u_signal_disp : int -> int -> int = "ocaml_sa_signal_disp"
external u_alarm_ms : int -> int = "ocaml_sa_u_alarm_ms"
external u_epoll : int array -> int array -> int -> int array = "ocaml_sa_u_epoll"
external u_tcp_listen : string -> int -> int array = "ocaml_sa_u_tcp_listen"
external u_tcp_connect : string -> int -> int array = "ocaml_sa_u_tcp_connect"
external u_unix_listen : string -> int array = "ocaml_sa_u_unix_listen"
external u_unix_connect : string -> int array = "ocaml_sa_u_unix_connect"
external u_accept : int -> int -> int array * string = "ocaml_sa_u_accept"
external u_peek : int -> bytes -> int -> int -> int = "ocaml_sa_u_peek"
external u_sockopt_int : int -> int -> int -> int -> int -> int array
  = "ocaml_sa_u_sockopt_int"
external u_sockopt_time : int -> int -> int -> int -> int
  = "ocaml_sa_u_sockopt_time"
external u_resolve : string -> int -> string array * int = "ocaml_sa_u_resolve"

(* WASM transport (JSPI, xiaohuoche final shape 2027-01-01): the
   browser has no sqrequest subprocess, so provider/webfetch HTTP
   goes through three host fetch externs. All three are suspending
   on WASM (WebAssembly.Suspending) and may only be reached under
   the promising entry (api.callAsync); a synchronous entry calling
   one throws, by JSPI construction. On native hosts they are
   absent exits: calling one is loud, never a fake success.
   fetch_start suspends until response headers: arguments are the
   URL, a header blob of "name: value\n" lines, and the request
   body; the answer is [| handle; http_status; errno |] with
   handle fd-shaped (see the epoll note in
   docs/JSPI-TURN-BOUNDARY.md) and errno 0 on success.
   fetch_read suspends for the next body chunk and answers like
   raw_read: >0 bytes copied, 0 at EOF, -errno on error/abort.
   fetch_close releases the handle; abort=1 cancels an in-flight
   body (interrupt path), abort=0 is the clean EOF close. *)
external fetch_start : string -> string -> string -> int array
  = "ocaml_sa_fetch_start"
external fetch_read : int -> bytes -> int -> int -> int
  = "ocaml_sa_fetch_read"
external fetch_close : int -> int -> int = "ocaml_sa_fetch_close"

(* Spawn-free sqlite (G7 route B, muse ruling 112715): the narrow
   extern family at ococ 194 sqlite_store's run_script seam, for
   hosts with no subprocess (browser Worker, JS line). Synchronous,
   unlike fetch: the host engine call runs on the calling thread
   under the OCaml-side mutex the store already holds. Native hosts
   have no such exit and a call is loud, never a fake success; DCE
   drops the family when unreferenced. Full contract, including
   the four ruled points, in docs/G7-SPAWN-VS-NOSPAWN-SQLITE.md.
   sqlite_open answers [| handle; errno; wal_exempt |]: wal_exempt
   is 1 exactly when the host could not honour journal_mode=WAL
   (the registered OPFS exemption), so the caller logs it instead
   of the pragma failing or vanishing silently; any other pragma
   failure is an open errno. sqlite_run executes one script and
   answers [| status; blob_len |]: status 0 ok, 1 SQL error,
   2 the 30s timeout fired (host progress-handler interrupt, loud
   error, never a hang), 3 unsupported dot-command; the result
   blob (stdout-shaped output lines on success, the error text
   normalized to the sqlite3 CLI shape on failure) stays host-side
   per handle and is drained with sqlite_read, so a large result
   never re-runs the script. Dot-commands are consumed by the host
   minimal surface (.bail on/off, .mode list, .headers off/on,
   .quit); anything else is status 3, never passed to the engine.
   sqlite_read copies the next blob chunk like fetch_read
   (>0 bytes, 0 at end, -errno); sqlite_close releases the handle
   and answers 0 or -errno. *)
external sqlite_open : string -> int array = "ocaml_sa_sqlite_open"
external sqlite_run : int -> string -> int array = "ocaml_sa_sqlite_run"
external sqlite_read : int -> bytes -> int -> int -> int
  = "ocaml_sa_sqlite_read"
external sqlite_close : int -> int = "ocaml_sa_sqlite_close"

(* Channels and the close-on-exec registry live in the runtime unit,
   because Sys.command needs the registry too and this unit cannot
   see the runtime's types. The primitive table bridges the three
   channel functions and the registry operations by name. *)
external chan_in : int -> in_channel = "ocaml_sa_chan_in"
external chan_out : int -> out_channel = "ocaml_sa_chan_out"
external fd_of_chan_in : in_channel -> int = "ocaml_sa_fd_of_chan"
external fd_of_chan_out : out_channel -> int = "ocaml_sa_fd_of_chan"
external cloexec_set : int -> bool -> unit = "ocaml_sa_cloexec_set"
external cloexec_closings : unit -> string = "ocaml_sa_cloexec_closings"
external cloexec_list : unit -> int list = "ocaml_sa_cloexec_list"
external strerror_rt : int -> string = "ocaml_sa_strerror"

(* Signals, sigmask, itimers, ioctl and the pty master descriptor,
   against the exits docs/SIGNALS-BEAR.md specifies. Every one sits
   behind a capability bit, because a backend without the exit
   answers an unknown extern with a stub that exits 99, and a
   program that only wanted raw mode must not die over an ioctl it
   never needed. exits_mask says which exits this build may call;
   the rest raise by name. signal_poll is the exception that needs
   no gate: with no handler installed it answers 0 from the
   collector's watched mask, before any backend call. *)
external exits_mask : unit -> int = "ocaml_sa_exits_mask"
external signal_poll : unit -> int = "ocaml_sa_signal_poll"
external u_sigprocmask : int -> int -> int -> int array
  = "ocaml_sa_sigprocmask"
external u_sigpending : unit -> int array = "ocaml_sa_sigpending"
external u_itimer : int -> int -> int -> int -> int array = "ocaml_sa_itimer"
external u_ioctl_buf : int -> int -> bytes -> int = "ocaml_sa_ioctl_buf"
external u_ioctl_arg : int -> int -> int -> int = "ocaml_sa_ioctl_arg"
external pty_spawn_h :
  string -> string array -> int -> int -> string -> int array
  = "ocaml_sa_pty_spawn"
external pty_op : int -> int -> int -> int -> int array = "ocaml_sa_pty_op"
external pty_master_fd : int -> int = "ocaml_sa_pty_master_fd"
external u_alarm_ms : int -> int = "ocaml_sa_alarm_ms"

(* ---------- errors ---------- *)

type error =
  | E2BIG | EACCES | EAGAIN | EBADF | EBUSY | ECHILD | EDEADLK | EDOM
  | EEXIST | EFAULT | EFBIG | EINTR | EINVAL | EIO | EISDIR | EMFILE
  | EMLINK | ENAMETOOLONG | ENFILE | ENODEV | ENOENT | ENOEXEC | ENOLCK
  | ENOMEM | ENOSPC | ENOSYS | ENOTDIR | ENOTEMPTY | ENOTTY | ENXIO
  | EPERM | EPIPE | ERANGE | EROFS | ESPIPE | ESRCH | EXDEV
  | EWOULDBLOCK | EINPROGRESS | EALREADY | ENOTSOCK | EDESTADDRREQ
  | EMSGSIZE | EPROTOTYPE | ENOPROTOOPT | EPROTONOSUPPORT
  | ESOCKTNOSUPPORT | EOPNOTSUPP | EPFNOSUPPORT | EAFNOSUPPORT
  | EADDRINUSE | EADDRNOTAVAIL | ENETDOWN | ENETUNREACH | ENETRESET
  | ECONNABORTED | ECONNRESET | ENOBUFS | EISCONN | ENOTCONN
  | ESHUTDOWN | ETOOMANYREFS | ETIMEDOUT | ECONNREFUSED | EHOSTDOWN
  | EHOSTUNREACH | ELOOP | EOVERFLOW | EUNKNOWNERR of int

exception Unix_error of error * string * string

(* Stock's Unix registers a Printexc printer for Unix_error, which
   is also why a program that mentions Unix gets Printexc's uncaught
   handler (probed: a float argument prints as a float there and as
   an underscore without Unix). The shape is stock's, quotes and
   escaping included, because Printf's %S does that part. *)
let error_name = function
  | E2BIG -> "Unix.E2BIG"
  | EACCES -> "Unix.EACCES"
  | EAGAIN -> "Unix.EAGAIN"
  | EBADF -> "Unix.EBADF"
  | EBUSY -> "Unix.EBUSY"
  | ECHILD -> "Unix.ECHILD"
  | EDEADLK -> "Unix.EDEADLK"
  | EDOM -> "Unix.EDOM"
  | EEXIST -> "Unix.EEXIST"
  | EFAULT -> "Unix.EFAULT"
  | EFBIG -> "Unix.EFBIG"
  | EINTR -> "Unix.EINTR"
  | EINVAL -> "Unix.EINVAL"
  | EIO -> "Unix.EIO"
  | EISDIR -> "Unix.EISDIR"
  | EMFILE -> "Unix.EMFILE"
  | EMLINK -> "Unix.EMLINK"
  | ENAMETOOLONG -> "Unix.ENAMETOOLONG"
  | ENFILE -> "Unix.ENFILE"
  | ENODEV -> "Unix.ENODEV"
  | ENOENT -> "Unix.ENOENT"
  | ENOEXEC -> "Unix.ENOEXEC"
  | ENOLCK -> "Unix.ENOLCK"
  | ENOMEM -> "Unix.ENOMEM"
  | ENOSPC -> "Unix.ENOSPC"
  | ENOSYS -> "Unix.ENOSYS"
  | ENOTDIR -> "Unix.ENOTDIR"
  | ENOTEMPTY -> "Unix.ENOTEMPTY"
  | ENOTTY -> "Unix.ENOTTY"
  | ENXIO -> "Unix.ENXIO"
  | EPERM -> "Unix.EPERM"
  | EPIPE -> "Unix.EPIPE"
  | ERANGE -> "Unix.ERANGE"
  | EROFS -> "Unix.EROFS"
  | ESPIPE -> "Unix.ESPIPE"
  | ESRCH -> "Unix.ESRCH"
  | EXDEV -> "Unix.EXDEV"
  | EWOULDBLOCK -> "Unix.EWOULDBLOCK"
  | EINPROGRESS -> "Unix.EINPROGRESS"
  | EALREADY -> "Unix.EALREADY"
  | ENOTSOCK -> "Unix.ENOTSOCK"
  | EDESTADDRREQ -> "Unix.EDESTADDRREQ"
  | EMSGSIZE -> "Unix.EMSGSIZE"
  | EPROTOTYPE -> "Unix.EPROTOTYPE"
  | ENOPROTOOPT -> "Unix.ENOPROTOOPT"
  | EPROTONOSUPPORT -> "Unix.EPROTONOSUPPORT"
  | ESOCKTNOSUPPORT -> "Unix.ESOCKTNOSUPPORT"
  | EOPNOTSUPP -> "Unix.EOPNOTSUPP"
  | EPFNOSUPPORT -> "Unix.EPFNOSUPPORT"
  | EAFNOSUPPORT -> "Unix.EAFNOSUPPORT"
  | EADDRINUSE -> "Unix.EADDRINUSE"
  | EADDRNOTAVAIL -> "Unix.EADDRNOTAVAIL"
  | ENETDOWN -> "Unix.ENETDOWN"
  | ENETUNREACH -> "Unix.ENETUNREACH"
  | ENETRESET -> "Unix.ENETRESET"
  | ECONNABORTED -> "Unix.ECONNABORTED"
  | ECONNRESET -> "Unix.ECONNRESET"
  | ENOBUFS -> "Unix.ENOBUFS"
  | EISCONN -> "Unix.EISCONN"
  | ENOTCONN -> "Unix.ENOTCONN"
  | ESHUTDOWN -> "Unix.ESHUTDOWN"
  | ETOOMANYREFS -> "Unix.ETOOMANYREFS"
  | ETIMEDOUT -> "Unix.ETIMEDOUT"
  | ECONNREFUSED -> "Unix.ECONNREFUSED"
  | EHOSTDOWN -> "Unix.EHOSTDOWN"
  | EHOSTUNREACH -> "Unix.EHOSTUNREACH"
  | ELOOP -> "Unix.ELOOP"
  | EOVERFLOW -> "Unix.EOVERFLOW"
  | EUNKNOWNERR n -> "Unix.EUNKNOWNERR " ^ string_of_int n

let () =
  Printexc.register_printer (function
    | Unix_error (e, fn, arg) ->
        Some
          (Printf.sprintf "Unix.Unix_error(%s, %S, %S)" (error_name e)
             fn arg)
    | _ -> None)

(* Linux errno numbers, the whole table stock maps. EAGAIN and
   EWOULDBLOCK are both 11 on Linux and stock answers EAGAIN, which
   is why ococ matching EWOULDBLOCK also matches EAGAIN everywhere
   it matters. Anything unlisted keeps its number in EUNKNOWNERR,
   as stock does. *)
let error_of_errno = function
  | 1 -> EPERM | 2 -> ENOENT | 3 -> ESRCH | 4 -> EINTR | 5 -> EIO
  | 6 -> ENXIO | 7 -> E2BIG | 8 -> ENOEXEC | 9 -> EBADF | 10 -> ECHILD | 11 -> EAGAIN
  | 12 -> ENOMEM | 13 -> EACCES | 14 -> EFAULT | 16 -> EBUSY
  | 17 -> EEXIST | 18 -> EXDEV | 19 -> ENODEV | 20 -> ENOTDIR
  | 21 -> EISDIR | 22 -> EINVAL | 23 -> ENFILE | 24 -> EMFILE
  | 25 -> ENOTTY | 27 -> EFBIG | 28 -> ENOSPC | 29 -> ESPIPE
  | 30 -> EROFS | 31 -> EMLINK | 32 -> EPIPE | 33 -> EDOM
  | 34 -> ERANGE | 35 -> EDEADLK | 36 -> ENAMETOOLONG | 37 -> ENOLCK
  | 38 -> ENOSYS | 39 -> ENOTEMPTY | 40 -> ELOOP
  | 75 -> EOVERFLOW | 88 -> ENOTSOCK | 89 -> EDESTADDRREQ
  | 90 -> EMSGSIZE | 91 -> EPROTOTYPE | 92 -> ENOPROTOOPT
  | 93 -> EPROTONOSUPPORT | 94 -> ESOCKTNOSUPPORT | 95 -> EOPNOTSUPP
  | 96 -> EPFNOSUPPORT | 97 -> EAFNOSUPPORT | 98 -> EADDRINUSE
  | 99 -> EADDRNOTAVAIL | 100 -> ENETDOWN | 101 -> ENETUNREACH
  | 102 -> ENETRESET | 103 -> ECONNABORTED | 104 -> ECONNRESET
  | 105 -> ENOBUFS | 106 -> EISCONN | 107 -> ENOTCONN
  | 108 -> ESHUTDOWN | 109 -> ETOOMANYREFS | 110 -> ETIMEDOUT
  | 111 -> ECONNREFUSED | 112 -> EHOSTDOWN | 113 -> EHOSTUNREACH
  | 114 -> EALREADY | 115 -> EINPROGRESS
  | n -> EUNKNOWNERR n

let errno_of_error = function
  | EPERM -> 1 | ENOENT -> 2 | ESRCH -> 3 | EINTR -> 4 | EIO -> 5
  | ENXIO -> 6 | E2BIG -> 7 | ENOEXEC -> 8 | EBADF -> 9 | ECHILD -> 10
  | EAGAIN | EWOULDBLOCK -> 11 | ENOMEM -> 12 | EACCES -> 13
  | EFAULT -> 14 | EBUSY -> 16 | EEXIST -> 17 | EXDEV -> 18
  | ENODEV -> 19 | ENOTDIR -> 20 | EISDIR -> 21 | EINVAL -> 22
  | ENFILE -> 23 | EMFILE -> 24 | ENOTTY -> 25 | EFBIG -> 27
  | ENOSPC -> 28 | ESPIPE -> 29 | EROFS -> 30 | EMLINK -> 31
  | EPIPE -> 32 | EDOM -> 33 | ERANGE -> 34 | EDEADLK -> 35
  | ENAMETOOLONG -> 36 | ENOLCK -> 37 | ENOSYS -> 38 | ENOTEMPTY -> 39
  | ELOOP -> 40 | EOVERFLOW -> 75 | ENOTSOCK -> 88 | EDESTADDRREQ -> 89
  | EMSGSIZE -> 90 | EPROTOTYPE -> 91 | ENOPROTOOPT -> 92
  | EPROTONOSUPPORT -> 93 | ESOCKTNOSUPPORT -> 94 | EOPNOTSUPP -> 95
  | EPFNOSUPPORT -> 96 | EAFNOSUPPORT -> 97 | EADDRINUSE -> 98
  | EADDRNOTAVAIL -> 99 | ENETDOWN -> 100 | ENETUNREACH -> 101
  | ENETRESET -> 102 | ECONNABORTED -> 103 | ECONNRESET -> 104
  | ENOBUFS -> 105 | EISCONN -> 106 | ENOTCONN -> 107 | ESHUTDOWN -> 108
  | ETOOMANYREFS -> 109 | ETIMEDOUT -> 110 | ECONNREFUSED -> 111
  | EHOSTDOWN -> 112 | EHOSTUNREACH -> 113 | EALREADY -> 114
  | EINPROGRESS -> 115 | EUNKNOWNERR n -> n

(* glibc strerror in the C locale. The runtime unit carries the
   errnos channels can produce; the socket and process ones join
   here rather than bloating every program that prints a line. *)
let error_message e =
  match errno_of_error e with
  | 10 -> "No child processes"
  | 25 -> "Inappropriate ioctl for device"
  | 33 -> "Numerical argument out of domain"
  | 34 -> "Numerical result out of range"
  | 35 -> "Resource deadlock avoided"
  | 37 -> "No locks available"
  | 38 -> "Function not implemented"
  | 75 -> "Value too large for defined data type"
  | 88 -> "Socket operation on non-socket"
  | 89 -> "Destination address required"
  | 90 -> "Message too long"
  | 91 -> "Protocol wrong type for socket"
  | 92 -> "Protocol not available"
  | 93 -> "Protocol not supported"
  | 94 -> "Socket type not supported"
  | 95 -> "Operation not supported"
  | 96 -> "Protocol family not supported"
  | 97 -> "Address family not supported by protocol"
  | 98 -> "Address already in use"
  | 99 -> "Cannot assign requested address"
  | 100 -> "Network is down"
  | 101 -> "Network is unreachable"
  | 102 -> "Network dropped connection on reset"
  | 103 -> "Software caused connection abort"
  | 104 -> "Connection reset by peer"
  | 105 -> "No buffer space available"
  | 106 -> "Transport endpoint is already connected"
  | 107 -> "Transport endpoint is not connected"
  | 108 -> "Cannot send after transport endpoint shutdown"
  | 109 -> "Too many references: cannot splice"
  | 110 -> "Connection timed out"
  | 111 -> "Connection refused"
  | 112 -> "Host is down"
  | 113 -> "No route to host"
  | 114 -> "Operation already in progress"
  | 115 -> "Operation now in progress"
  | n -> strerror_rt n

(* Updating one of this file's tables without losing another
   thread's update. The scheduler only switches at a call, a loop
   back edge or a blocking system call, and there is none of those
   between the physical-equality test and the store, so test and
   store are one step and a changed table simply gets the function
   run again on what is actually there. A mutex would be the
   ordinary answer and it is the wrong one here: these tables are
   read between fork and execve, and a lock another thread happened
   to hold at the fork names a thread the child does not have. The
   plain read-filter-store this replaces lost updates for real --
   with the stdio window gone, eight threads of gzip captures still
   hung two runs in five, and the stuck child was holding its own
   four pipe ends because a concurrent cloexec update had been
   overwritten by one computed from a list read before it. *)
let rec update_table table f =
  let old = !table in
  let nw = f old in
  if !table != old then update_table table f else table := nw

let fail errno fn arg = raise (Unix_error (error_of_errno errno, fn, arg))
let fail_e e fn arg = raise (Unix_error (e, fn, arg))

(* A missing backend exit, said out loud where it is needed. This
   is Failure rather than Unix_error on purpose: ococ catches
   Unix_error around half its process code and degrades, and a
   silently degraded sqlite store is worse than a crash that names
   the gap. *)
let no_exit what =
  raise
    (Failure
       ("Unix." ^ what
        ^ ": the ocaml-sci backend has no exit for this yet (it is on \
           the note to bear in docs/UNIX-BEAR.md); refusing rather \
           than faking the semantics"))

(* The same refusal for the signal batch, naming its own note. *)
let no_signal_exit what =
  raise
    (Failure
       ("Unix." ^ what
        ^ ": the ocaml-sci backend has no exit for this yet (it is \
           specified in docs/SIGNALS-BEAR.md and the frontend is \
           written against it, behind the --exits capability); \
           refusing rather than faking the semantics"))

let have_signals () = exits_mask () land 1 <> 0
let have_sigmask () = exits_mask () land 2 <> 0
let have_itimer () = exits_mask () land 4 <> 0
let have_ioctl () = exits_mask () land 8 <> 0
let have_pty_fd () = exits_mask () land 16 <> 0
let have_term_restore () = exits_mask () land 32 <> 0

(* Pty children and masters, in their own tables because the
   backend's pty handle is a different registry from the spawn
   handle and the numbers can collide. The spawn and resize stubs
   are at the end of this file, where the terminal code is; close,
   waitpid and kill consult these tables too, because ococ closes,
   reaps and hangs up its terminals through the ordinary calls. *)
let pty_children : (int * int) list ref = ref []
let pty_masters : (int * int) list ref = ref []

let handle_unix_error f x =
  try f x
  with Unix_error (e, fn, arg) ->
    prerr_string fn;
    prerr_string ": ";
    if arg <> "" then begin prerr_string arg; prerr_string ": " end;
    prerr_string (error_message e);
    prerr_newline ();
    exit 2

(* Paths get the same treatment the runtime gives Sys paths, for the
   same probed reasons: sa_std truncates at a NUL without saying so,
   and its path buffer refuses at 4095 bytes without writing an
   errno. Stock synthesizes ENOENT for a NUL and ENAMETOOLONG past
   PATH_MAX. *)
let check_path fn path =
  if String.contains path '\000' then fail 2 fn path;
  if String.length path >= 4096 then fail 36 fn path

let check_string fn s =
  if String.contains s '\000' then fail 22 fn s

(* ---------- descriptors ---------- *)

type file_descr = int

let stdin = 0
let stdout = 1
let stderr = 2

(* The real dup2, bear's sa_dup2. The loop this replaces was exact
   in one thread -- dup gives the lowest free descriptor -- and
   wrong the moment another thread could open a file inside it,
   which Threads made ordinary. Stock's edges, probed: dup2 of a
   descriptor onto itself with no cloexec argument does nothing,
   even when the descriptor is bad, while naming cloexec either way
   makes the kernel judge it and a bad one answers EBADF. *)
let dup_to fn src dst =
  if src <> dst then begin
    let r = u_dup2 src dst 0 in
    if r < 0 then fail (-r) fn "";
    cloexec_set dst false
  end

let close fd =
  cloexec_set fd false;
  (* A pty master here is our dup of the backend's borrowed
     descriptor, so closing takes both: the dup goes, and the
     session closes through its handle, which is the only close
     bear's contract allows for the original. Skipping the second
     half would leave the terminal open after the program closed
     it, and the child would never see the hangup. *)
  let handle = List.assoc_opt fd !pty_masters in
  update_table pty_masters (List.filter (fun (f, _) -> f <> fd));
  let r = raw_close fd in
  (match handle with Some h -> ignore (pty_op 5 h 0 0) | None -> ());
  if r < 0 then fail (-r) "close" ""

let dup ?cloexec fd =
  (* F_DUPFD_CLOEXEC makes the copy and the flag one act, so no
     other thread's exec can catch the descriptor in between. *)
  let d =
    match cloexec with
    | Some true -> u_fcntl fd 1030 0
    | _ -> u_dup fd
  in
  if d < 0 then fail (-d) "dup" "";
  (match cloexec with Some b -> cloexec_set d b | None -> ());
  d

let dup2 ?cloexec src dst =
  match cloexec with
  | None -> dup_to "dup2" src dst
  | Some b ->
      let r = u_dup2 src dst (if b then 524288 else 0) in
      if r < 0 then fail (-r) "dup2" "";
      cloexec_set dst b

(* The net family's fcntl is generic underneath -- F_GETFL, flip
   O_NONBLOCK, F_SETFL -- so it works on any descriptor, probed on a
   socketpair and a regular file. A bad descriptor answers status 2
   with no errno, which is EBADF in this context and nothing else it
   could be. *)
(* Remembered as well as applied, because a socket that has not
   been bound yet is still a placeholder and the real socket has to
   inherit the flag when it materializes. *)
let nonblock_fds : int list ref = ref []

let set_nonblock fd =
  if u_nonblock fd 1 <> 0 then fail 9 "set_nonblock" "";
  if not (List.mem fd !nonblock_fds) then nonblock_fds := fd :: !nonblock_fds

let clear_nonblock fd =
  if u_nonblock fd 0 <> 0 then fail 9 "clear_nonblock" "";
  update_table nonblock_fds (List.filter (fun f -> f <> fd))

(* Close-on-exec is the kernel flag plus a registry. The flag is
   real since sa_fcntl landed, so an exec closes the descriptor
   itself; the registry stays for the backend spawn routes, which
   inherit descriptors a shell then closes by number. A bad
   descriptor answers EBADF under set_close_on_exec for both
   functions, probed -- stock's clear is the same C stub with the
   flag flipped, and its diagnostic never learned the difference. *)
let set_close_on_exec fd =
  let r = u_fcntl fd 2 1 in
  if r < 0 then fail (-r) "set_close_on_exec" "";
  cloexec_set fd true

let clear_close_on_exec fd =
  let r = u_fcntl fd 2 0 in
  if r < 0 then fail (-r) "set_close_on_exec" "";
  cloexec_set fd false

(* Kernel flag and registry together, for descriptors this layer
   just created. The registry alone was enough for our own spawn
   and exec routes, which close by number, but the flag itself
   stayed clear, so /proc/self/fdinfo disagreed with stock and any
   descriptor that reached a real execve another way leaked.
   ococ 0.1.42's test_cloexec caught the listener this way. *)
let apply_cloexec fd b =
  ignore (u_fcntl fd 2 (if b then 1 else 0));
  cloexec_set fd b

let in_channel_of_descr fd = chan_in fd
let out_channel_of_descr fd = chan_out fd
let descr_of_in_channel ic = fd_of_chan_in ic
let descr_of_out_channel oc = fd_of_chan_out oc

(* ---------- basic file IO ---------- *)

type open_flag =
  | O_RDONLY | O_WRONLY | O_RDWR | O_NONBLOCK | O_APPEND | O_CREAT
  | O_TRUNC | O_EXCL | O_NOCTTY | O_DSYNC | O_SYNC | O_RSYNC
  | O_SHARE_DELETE | O_CLOEXEC | O_KEEPEXEC

type file_perm = int

(* sa_std's own flag bits only spell the access mode here, because
   they cannot say O_RDONLY|O_APPEND: read|append in sa bits comes
   out RDWR, probed. Everything else rides in custom_flags as real
   Linux bits, and each one was probed to take effect. O_CLOEXEC
   goes both ways at once -- the kernel flag for truth, the registry
   for our spawn routes, which hide by number. *)
let openfile path flags perm =
  check_path "open" path;
  let access = ref 0 and custom = ref 0 and clo = ref false in
  List.iter
    (function
      | O_RDONLY -> access := !access lor 1
      | O_WRONLY -> access := !access lor 2
      | O_RDWR -> access := 3
      | O_NONBLOCK -> custom := !custom lor 2048
      | O_APPEND -> custom := !custom lor 1024
      | O_CREAT -> custom := !custom lor 64
      | O_TRUNC -> custom := !custom lor 512
      | O_EXCL -> custom := !custom lor 128
      | O_NOCTTY -> custom := !custom lor 256
      | O_DSYNC -> custom := !custom lor 4096
      | O_SYNC | O_RSYNC -> custom := !custom lor 1052672
      | O_SHARE_DELETE -> ()
      | O_CLOEXEC -> custom := !custom lor 524288; clo := true
      | O_KEEPEXEC -> custom := !custom land lnot 524288; clo := false)
    flags;
  let sa = if !access = 0 then 1 else !access in
  let fd, errno = raw_open path sa perm !custom in
  if errno <> 0 then fail errno "open" path;
  cloexec_set fd !clo;
  fd

let fsync fd =
  let e = u_fsync fd in
  if e <> 0 then fail e "fsync" ""

let check_range fn total ofs len =
  if ofs < 0 || len < 0 || ofs > total - len then
    invalid_arg ("Unix." ^ fn)

(* One read, whatever the kernel gives. EINTR surfaces as stock
   surfaces it -- ococ matches EINTR in eleven places and retries
   itself, so swallowing it here would change its behaviour. Two
   polls bracket the blocking call, and both earn their place. The
   one before keeps a signal that landed a moment ago from waiting
   out a read that may never return, which is what stock's blocking
   section does; the one on EINTR runs the handler before the
   Unix_error goes up, so notty's winched flag is already set when
   Term.event catches the interruption and loops, and a handler
   that raises wins over the EINTR entirely. Both shapes were
   probed against stock, including the raising handler. *)
let read fd buf ofs len =
  check_range "read" (Bytes.length buf) ofs len;
  if len = 0 then 0
  else begin
    ignore (signal_poll ());
    let r = raw_read fd buf ofs len in
    if r = -4 then begin ignore (signal_poll ()); fail 4 "read" "" end
    else if r < 0 then fail (-r) "read" "" else r
  end

(* Stock write is ONE write(2) and returns the partial count: on a
   nonblocking pipe a frame over the 64KiB pipe capacity returns
   65536, and the caller advances and retries on EAGAIN. Looping
   here until everything was out, then raising EAGAIN once the
   pipe filled, lost the progress count; ococ's bounded frame
   writer retried from offset 0 and spliced a second copy of the
   frame head into provider request bodies over 64KiB, which the
   gateway answered with an empty-body HTTP 400 once a session's
   history and tool results grew past the pipe capacity
   (2026-12-22, test/unix/33_nonblock_write.ml). A closed pipe
   reaches the EPIPE branch only when the program ignored
   SIGPIPE, which ococ does in five places; otherwise the signal
   kills the process first, exactly as stock dies, probed both
   ways. *)
let write fd buf ofs len =
  check_range "write" (Bytes.length buf) ofs len;
  if len = 0 then 0
  else begin
    ignore (signal_poll ());
    let r = raw_write fd buf ofs len in
    if r = -4 then begin ignore (signal_poll ()); fail 4 "write" "" end
    else if r < 0 then fail (-r) "write" "" else r
  end

let single_write fd buf ofs len =
  check_range "single_write" (Bytes.length buf) ofs len;
  write fd buf ofs len

let write_substring fd s ofs len =
  check_range "write_substring" (String.length s) ofs len;
  write fd (Bytes.unsafe_of_string s) ofs len

let single_write_substring fd s ofs len =
  check_range "single_write_substring" (String.length s) ofs len;
  single_write fd (Bytes.unsafe_of_string s) ofs len

type seek_command = SEEK_SET | SEEK_CUR | SEEK_END

let whence = function SEEK_SET -> 0 | SEEK_CUR -> 1 | SEEK_END -> 2

let lseek fd off cmd =
  let pos, errno = raw_seek fd (whence cmd) off in
  if errno <> 0 then fail errno "lseek" "";
  pos

let ftruncate fd len =
  let e = u_ftruncate fd len in
  if e <> 0 then fail e "ftruncate" ""

(* truncate by name opens the file write-only and truncates the
   descriptor, which is what glibc does underneath anyway; the
   errno for a directory or a missing file comes from the open and
   matches. *)
let truncate path len =
  check_path "truncate" path;
  let fd, errno = raw_open path 2 0 0 in
  if errno <> 0 then fail errno "truncate" path;
  let e = u_ftruncate fd len in
  ignore (raw_close fd);
  if e <> 0 then fail e "truncate" path
(* A small whole-file read for /proc and /etc, where the true values
   live for things the backend has no exit for: effective ids,
   groups, hostname, process times, passwd and group entries, the
   initial environment and the local time zone. *)
let read_whole path =
  let fd, e = raw_open path 1 0 0 in
  if e <> 0 then raise (Unix_error (error_of_errno e, "open", path));
  let buf = Buffer.create 4096 in
  let chunk = Bytes.create 8192 in
  let rec go () =
    let r = raw_read fd chunk 0 8192 in
    if r > 0 then begin Buffer.add_subbytes buf chunk 0 r; go () end
  in
  go ();
  ignore (raw_close fd);
  Buffer.contents buf

let read_whole_opt path = try Some (read_whole path) with _ -> None

(* ---------- file status ---------- *)

type file_kind = S_REG | S_DIR | S_CHR | S_BLK | S_LNK | S_FIFO | S_SOCK

type stats = {
  st_dev : int; st_ino : int; st_kind : file_kind; st_perm : file_perm;
  st_nlink : int; st_uid : int; st_gid : int; st_rdev : int;
  st_size : int; st_atime : float; st_mtime : float; st_ctime : float;
}

(* The raw array is the x86-64 struct stat the probe read out of the
   metadata handle, because the backend's own accessors mask the
   type bits off the mode and answer rdev 0 forever. Times keep
   their nanoseconds, so st_mtime comparisons in ococ's cache code
   see what stock sees. *)
let kind_of_mode m =
  match m land 0o170000 with
  | 0o100000 -> S_REG
  | 0o040000 -> S_DIR
  | 0o020000 -> S_CHR
  | 0o060000 -> S_BLK
  | 0o120000 -> S_LNK
  | 0o010000 -> S_FIFO
  | 0o140000 -> S_SOCK
  | _ -> S_REG

let time_of sec ns = float_of_int sec +. (float_of_int ns /. 1e9)

let stats_of a =
  { st_dev = a.(0); st_ino = a.(1); st_kind = kind_of_mode a.(3);
    st_perm = a.(3) land 0o7777; st_nlink = a.(2); st_uid = a.(4);
    st_gid = a.(5); st_rdev = a.(6); st_size = a.(7);
    st_atime = time_of a.(8) a.(9); st_mtime = time_of a.(10) a.(11);
    st_ctime = time_of a.(12) a.(13) }

let lstat_raw fn path =
  let a, e = u_stat 0 path in
  if e <> 0 then fail e fn path;
  a

let lstat path =
  check_path "lstat" path;
  stats_of (lstat_raw "lstat" path)

(* One call now. The O_PATH, canonicalize, metadata route this
   replaces existed because the backend had lstat and nothing else,
   and it carried a race window between its three calls that a real
   stat does not have. *)
let stat_raw fn path =
  let a, e = u_stat 1 path in
  if e <> 0 then fail e fn path;
  a

let stat path =
  check_path "stat" path;
  stats_of (stat_raw "stat" path)

let realpath path =
  check_path "realpath" path;
  let fd, errno = raw_open path 0 0 2097152 in
  if errno <> 0 then fail errno "realpath" path;
  ignore (raw_close fd);
  let real, e = u_path_str 1 path in
  if e <> 0 then fail e "realpath" path;
  real

(* Any descriptor, anonymous included. fstat used to name the
   descriptor through /proc/self/fd/N, so a pipe, a socket or a
   deleted file got a loud Failure; sa_fstat fills the same kernel
   record the path calls do, and a pipe honestly reads as S_FIFO. *)
let fstat_raw fn fd =
  let a, e = u_fstat fd in
  if e <> 0 then fail e fn "";
  a

let fstat fd = stats_of (fstat_raw "fstat" fd)

let isatty fd = u_isatty fd <> 0

module LargeFile = struct
  type stats = {
    st_dev : int; st_ino : int; st_kind : file_kind; st_perm : file_perm;
    st_nlink : int; st_uid : int; st_gid : int; st_rdev : int;
    st_size : int64; st_atime : float; st_mtime : float; st_ctime : float;
  }

  let of_raw a =
    let s = stats_of a in
    { st_dev = s.st_dev; st_ino = s.st_ino; st_kind = s.st_kind;
      st_perm = s.st_perm; st_nlink = s.st_nlink; st_uid = s.st_uid;
      st_gid = s.st_gid; st_rdev = s.st_rdev;
      st_size = Int64.of_int s.st_size; st_atime = s.st_atime;
      st_mtime = s.st_mtime; st_ctime = s.st_ctime }

  (* Positions and sizes past 2^62 do not exist on a real file, and
     the raw layer speaks i64, so the int64 face is the same calls
     with a wider label. A value that cannot be an int refuses
     rather than wrapping. *)
  let to_int fn n =
    if n > Int64.of_int max_int || n < Int64.of_int min_int then
      fail 22 fn "";
    Int64.to_int n

  let lseek fd off cmd = Int64.of_int (lseek fd (to_int "lseek" off) cmd)
  let truncate p n = truncate p (to_int "truncate" n)
  let ftruncate fd n = ftruncate fd (to_int "ftruncate" n)

  let stat p =
    check_path "stat" p;
    of_raw (stat_raw "stat" p)

  let lstat p =
    check_path "lstat" p;
    of_raw (lstat_raw "lstat" p)

  let fstat fd = of_raw (fstat_raw "fstat" fd)
end

(* ---------- names, permissions, ownership ---------- *)

let unlink path =
  check_path "unlink" path;
  let e = raw_unlink path in
  if e <> 0 then fail e "unlink" path

let rename src dst =
  check_path "rename" src;
  check_path "rename" dst;
  let e = raw_rename src dst in
  if e <> 0 then fail e "rename" src

(* link's ?follow defaults to true in stock, which dereferences a
   symbolic source. The backend's hard_link is link(2) and does not
   follow, so the following case resolves the name first -- with the
   same small race stat has, and for the same reason. *)
let link ?(follow = true) src dst =
  check_path "link" src;
  check_path "link" dst;
  let src = if follow then (try realpath src with Unix_error _ -> src) else src in
  let e = u_link2 0 src dst in
  if e <> 0 then fail e "link" src

let symlink ?to_dir:_ src dst =
  check_string "symlink" src;
  check_path "symlink" dst;
  let e = u_link2 1 src dst in
  if e <> 0 then fail e "symlink" src

let has_symlink () = true

(* read_link truncates at 512 bytes and calls it success, probed
   with a 600-byte target. The link's own size is the true length,
   so an over-long target refuses loudly here instead of handing
   back a plausible prefix. *)
let readlink path =
  check_path "readlink" path;
  let a = lstat_raw "readlink" path in
  if a.(7) > 512 then
    raise
      (Failure
         ("Unix.readlink: target is " ^ string_of_int a.(7)
          ^ " bytes and the backend's read_link buffer is 512, \
             truncating quietly; refusing (docs/UNIX-BEAR.md)"));
  let s, e = u_path_str 0 path in
  if e <> 0 then fail e "readlink" path;
  s

let chmod path perm =
  check_path "chmod" path;
  let r = u_chmod path perm in
  if r < 0 then fail (-r) "chmod" path

(* The descriptor itself, not its /proc name, so an anonymous or
   deleted file chmods the way stock chmods it. *)
let fchmod fd perm =
  let r = u_fchmod fd perm in
  if r < 0 then fail (-r) "fchmod" ""

let chown path uid gid =
  check_path "chown" path;
  let e = u_chown path uid gid in
  if e <> 0 then fail e "chown" path

let fchown fd uid gid =
  let e = u_fchown fd uid gid in
  if e <> 0 then fail e "fchown" ""

let umask mask = u_umask mask

type access_permission = R_OK | W_OK | X_OK | F_OK

(* faccessat through bear's sa_access, real ids and all. Judging
   R/W/X from the stat record and /proc/self/status was the old
   route, and it could not see an ACL or a capability; the kernel
   can, so the kernel answers. *)
let access path perms =
  check_path "access" path;
  let mode =
    List.fold_left
      (fun m -> function
        | F_OK -> m | R_OK -> m lor 4 | W_OK -> m lor 2 | X_OK -> m lor 1)
      0 perms
  in
  let r = u_access path mode in
  if r < 0 then fail (-r) "access" path

let utimes path atime mtime =
  check_path "utimes" path;
  let now = float_of_int (u_now_ns ()) /. 1e9 in
  let a, m = if atime = 0.0 && mtime = 0.0 then (now, now) else (atime, mtime) in
  (* set_times_ms is millisecond precision and 0,0 really means the
     epoch there, probed, which is why "both zero means now" lives
     in this layer. Sub-millisecond times round, where stock keeps
     microseconds. *)
  let ms t = int_of_float (t *. 1000.0) in
  let e = u_set_times path (ms a) (ms m) in
  if e <> 0 then fail e "utimes" path

(* ---------- directories ---------- *)

let mkdir path perm =
  check_path "mkdir" path;
  let e = raw_mkdir path perm in
  if e <> 0 then fail e "mkdir" path

let rmdir path =
  check_path "rmdir" path;
  let e = raw_rmdir path in
  if e <> 0 then fail e "rmdir" path

(* The backend's chdir writes no errno, so the O_PATH|O_DIRECTORY
   probe goes first and its errno is the one raised, the same route
   Sys.chdir takes. *)
let chdir path =
  check_path "chdir" path;
  let fd, errno = raw_open path 0 0 (2097152 lor 65536) in
  if errno <> 0 then fail errno "chdir" path;
  ignore (raw_close fd);
  if raw_chdir path <> 0 then fail 13 "chdir" path

let getcwd () =
  let s = raw_getcwd () in
  if s = "" then fail 2 "getcwd" "" else s

let chroot path =
  check_path "chroot" path;
  let e = u_chroot path in
  if e <> 0 then fail e "chroot" path

(* A directory handle is the listing plus a cursor. The backend
   reads getdents64 in the directory's own order and skips dot and
   dotdot, while stock readdir hands both back, so they go back in
   at the front where the kernel puts them. Two deviations stay:
   the listing is taken at opendir, so entries created afterwards
   are invisible, and rewinddir re-reads rather than rewinding a
   kernel stream. ococ does not use opendir at all -- Sys.readdir
   covers it there -- so this is for the corpus and for honesty. *)
type dir_handle = { dir_path : string; mutable dir_entries : string array;
                    mutable dir_pos : int; mutable dir_open : bool }

let read_dir fn path =
  let a, e = raw_readdir path in
  if e <> 0 then fail e fn path;
  Array.append [| "."; ".." |] a

let opendir path =
  check_path "opendir" path;
  { dir_path = path; dir_entries = read_dir "opendir" path; dir_pos = 0;
    dir_open = true }

let readdir d =
  if not d.dir_open then fail 9 "readdir" d.dir_path;
  if d.dir_pos >= Array.length d.dir_entries then raise End_of_file;
  let s = d.dir_entries.(d.dir_pos) in
  d.dir_pos <- d.dir_pos + 1;
  s

let rewinddir d =
  if not d.dir_open then fail 9 "rewinddir" d.dir_path;
  d.dir_entries <- read_dir "rewinddir" d.dir_path;
  d.dir_pos <- 0

let closedir d = d.dir_open <- false

(* A real fifo now. The backend's sa_fs_mkfifo issued system call
   80, which is chdir, and the probe watched it move the process
   into an existing directory; bear's fc548aa issues mknod with
   S_IFIFO, so this stops refusing. *)
let mkfifo path perm =
  check_path "mkfifo" path;
  let r = u_mkfifo path perm in
  if r < 0 then fail (-r) "mkfifo" path

(* ---------- environment ---------- *)

(* The initial environment comes from /proc/self/environ, read once.
   The backend's own vars_json eats about 128KB of arena per call
   without checking bounds, and its set_var writes a table that
   spawned children never see, probed twice. So this layer keeps the
   truth itself: an ordered list, putenv updating it in place the
   way glibc does, and the spawn routes below handing children the
   merged result. set_var still gets called, because Sys.getenv
   reads the backend's table and the two must not disagree. *)
let environ : (string * string) list ref =
  let initial =
    match read_whole_opt "/proc/self/environ" with
    | None -> []
    | Some s ->
        List.filter_map
          (fun e ->
            match String.index_opt e '=' with
            | Some i when i > 0 ->
                Some (String.sub e 0 i,
                      String.sub e (i + 1) (String.length e - i - 1))
            | _ -> None)
          (String.split_on_char '\000' s)
  in
  ref initial

let environ_dirty = ref false

let environment () =
  Array.of_list (List.map (fun (k, v) -> k ^ "=" ^ v) !environ)

let unsafe_environment = environment

let getenv name =
  match List.assoc_opt name !environ with
  | Some v -> v
  | None -> raise Not_found

let unsafe_getenv = getenv

let putenv name value =
  if name = "" || String.contains name '=' || String.contains name '\000'
     || String.contains value '\000'
  then fail 22 "putenv" name;
  environ_dirty := true;
  if List.mem_assoc name !environ then
    environ :=
      List.map (fun (k, v) -> if k = name then (k, value) else (k, v)) !environ
  else environ := !environ @ [ (name, value) ];
  ignore (u_env_set name value)

(* ococ's ocaml_unsetenv C stub: unsetenv(3) with the result
   ignored, so an empty name, a name with '=' and a name that was
   never set all answer unit quietly, exactly as glibc leaves them.
   The list and the backend table move together, for putenv's
   reason: Unix.environment and the spawn routes read the list,
   Sys.getenv reads the table. *)
let unsetenv_stub name =
  if name <> "" && not (String.contains name '=')
     && not (String.contains name '\000')
  then begin
    environ_dirty := true;
    environ := List.filter (fun (k, _) -> k <> name) !environ;
    ignore (u_env_unset name)
  end

(* ---------- processes ---------- *)

type process_status = WEXITED of int | WSIGNALED of int | WSTOPPED of int
type wait_flag = WNOHANG | WUNTRACED

(* OCaml's Sys.sig* are negative abstract numbers in a fixed order,
   and the kernel wants Linux numbers. Positive numbers pass through
   as OS numbers, which is what stock does with a number it does not
   recognize, and a signal death comes back abstract when there is
   an abstract name for it. *)
let linux_signals =
  [ 6; 14; 8; 1; 4; 2; 9; 13; 3; 11; 15; 10; 12; 17; 18; 19; 20; 21;
    22; 26; 27; 7; 29; 31; 5; 23; 24; 25 ]

let os_signal n =
  if n < 0 then
    match List.nth_opt linux_signals (-n - 1) with Some s -> s | None -> -1
  else n

let abstract_signal n =
  let rec go i = function
    | [] -> n
    | x :: r -> if x = n then -(i + 1) else go (i + 1) r
  in
  go 0 linux_signals

let status_of_raw raw =
  let low = raw land 127 in
  if raw land 255 = 127 then WSTOPPED (abstract_signal ((raw lsr 8) land 255))
  else if low = 0 then WEXITED ((raw lsr 8) land 255)
  else WSIGNALED (abstract_signal low)

(* Children this process started through spawn, pid to backend
   handle. Waitpid and kill do not stand on this table any more --
   the kernel knows every child by pid, forked or spawned -- but the
   table stays as the record of which handles are ours, a reaped
   child leaves it at once, and a forked child forgets it whole,
   because those handles name the parent's children and a stale one
   could close a shared descriptor or steal the parent's wait. *)
let children : (int * int) list ref = ref []

(* When the armed alarm fires, in nanoseconds, or 0 for none.
   sa_alarm does not answer the previous timer, and Unix.alarm owes
   its caller the seconds that were left, so the deadline lives
   here. A forked child clears it: the interval timer is not
   inherited, whatever the copy of this ref believes. *)
let alarm_deadline = ref 0

let register_child pid handle = children := (pid, handle) :: !children

let forget_child pid =
  update_table children (List.filter (fun (p, _) -> p <> pid))


let getpid () = (u_ids ()).(0)
let getppid () = (u_ids ()).(1)

(* Finding the program before spawning it. The backend's spawn
   answers 127 for a program that does not exist, indistinguishable
   from a program that exits 127, so the check here is what turns
   ENOENT and EACCES into true Unix_errors. The search follows
   execvp: a name with a slash is used as given, otherwise PATH from
   the environment the child will actually get, an empty element
   meaning the current directory, and a file that exists but cannot
   execute remembers EACCES in case nothing better turns up. *)
let find_prog fn prog env search =
  let usable p =
    match (try Some (stat_raw fn p) with Unix_error _ -> None) with
    | None -> `Missing
    | Some a ->
        if a.(3) land 0o170000 = 0o040000 then `Denied
        else begin
          try access p [ X_OK ]; `Ok p with Unix_error _ -> `Denied
        end
  in
  if (not search) || String.contains prog '/' then
    match usable prog with
    | `Ok p -> p
    | `Denied -> fail 13 fn prog
    | `Missing ->
        let fd, e = raw_open prog 0 0 2097152 in
        if e <> 0 then fail e fn prog;
        ignore (raw_close fd);
        fail 13 fn prog
  else begin
    let path =
      match
        List.find_map
          (fun e ->
            if String.length e >= 5 && String.sub e 0 5 = "PATH=" then
              Some (String.sub e 5 (String.length e - 5))
            else None)
          (Array.to_list env)
      with
      | Some p -> p
      | None -> "/bin:/usr/bin"
    in
    let denied = ref false in
    let rec go = function
      | [] -> if !denied then fail 13 fn prog else fail 2 fn prog
      | d :: r ->
          let d = if d = "" then "." else d in
          (match usable (d ^ "/" ^ prog) with
           | `Ok p -> p
           | `Denied -> denied := true; go r
           | `Missing -> go r)
    in
    go (String.split_on_char ':' path)
  end

(* Spawning, with everything the backend leaves to us done here.

   The environment is the interesting part. spawn_command_ext has no
   envp and children inherit the original environ, so putenv is
   invisible to them and create_process_env has nowhere to put its
   argument. The route that works is /usr/bin/env -i with the whole
   environment as arguments, and /bin/bash -c 'exec -a ...' inside
   it when args.(0) differs from the program, because this coreutils
   env has no -a. Both programs exec rather than fork, so the pid,
   the exit status and the signal death are the real program's, and
   the probe of the shell shape confirmed argv0, the environment and
   the exit code all arrive intact. It costs two execs and it spends
   the backend's argv staging area on the environment, which brings
   up the limit below. An unchanged environment skips all of it and
   spawns directly.

   That staging area used to be about 7.9KB and unchecked: 9000
   bytes of arguments silently answered 127 and 20000 segfaulted
   the parent, measured in the IO section, and an ordinary server
   environment (8720 bytes with the command) met the wall for real
   in ococ's pty route. Bear's 6dfa456 stages the pty argv in an
   mmap sized to the vector, capped at 4096 entries, 1MiB for one
   string and 4MiB in total, answering ERR_NOMEM past that. The
   budget below mirrors those caps with a margin under the total,
   so the refusal still happens here, loudly and with the numbers,
   before the backend has to answer for it. Create_process and the
   exec family no longer pass through here at all: they fork and
   take the vector execve, so this budget now guards only the pty
   wrapper. *)
let spawn_budget = 4_000_000
let spawn_max_entries = 4096
let spawn_max_entry = 1_000_000

(* The child's stdio, arranged by the child. This used to happen in
   the parent around the spawn -- with_stdio swapped 0, 1 and 2,
   spawned, and swapped back -- because the backend spawn it was
   written for took no descriptors. Spawn has been a real fork and
   execve since the execve batch landed, so the window that shape
   needed was pure cost by the time Threads arrived, and ococ paid
   it twice in public: a cold serve whose curl response landed in
   the server's own stdout, and a TUI with "gzip: compressed data
   not written to a terminal" written across it. The mechanism is
   plain once the window is measured. It was not the fork alone;
   find_prog's PATH search and the environment walk sat inside it,
   every blocking call in there drops the runtime lock, and the
   preemption tick switches besides, so concurrent spawns did not
   need bad luck to overlap, they needed good luck not to. One
   thread restoring the terminal onto 1 while another was between
   its swap and its fork is the whole gzip story, and a pipe opened
   in the hole dup_to leaves under 0, 1 or 2 is worse. The
   single-threaded shapes were never broken, which is why the
   corpus stayed green: pipe, temp file and fork+dup2+exec all
   matched stock byte for byte before this change, and eight
   threads of ococ's own gzip capture lost or crossed nearly every
   round trip and then hung.

   What the parent still owes is the error stock raises there. A
   descriptor that is not open answers EBADF named create_process
   with the program as the argument, and it beats a missing program
   to the exception, both probed; the dup probe is the check, and
   it publishes nothing, so another thread cannot observe it beyond
   a number being briefly taken. An identity descriptor is not
   checked, because stock does not check it either: a closed
   stdout requested as stdout stays closed in the child, and a
   close-on-exec one closes there, which the registry walk after
   the redirection still delivers because only a descriptor the
   redirection actually moved leaves the registry.

   The redirection itself runs between fork and execve, where the
   process has one thread and its own descriptor table, so dup_to's
   lowest-free argument holds exactly and no lock has to be held
   across anything. Sources that are themselves 0, 1 or 2 are copied
   above 2 before anything moves, so swapping stdout and stderr
   cannot eat its own source and a copy cannot land on a closed
   standard slot that a later target is about to claim -- the old
   parent code took its saved copies with a bare dup, and with
   stdout closed the copy of stdin landed on 1 and the restore then
   handed the parent stdin for a stdout. A descriptor another
   thread closes between the parent's check and the fork fails in
   the child, and the child exits 127 rather than letting an
   exception print into whatever 2 currently is; that is the same
   recorded race the missing error pipe already leaves for execve
   itself, and a real pipe2 with O_CLOEXEC is what would close
   both. *)
let check_stdio fn prog (i, o, e) =
  List.iter
    (fun (dst, src) ->
      if src <> dst then begin
        let d = u_dup src in
        if d < 0 then fail (-d) fn prog;
        ignore (raw_close d)
      end)
    [ (0, i); (1, o); (2, e) ]

let redirect_stdio fn (i, o, e) =
  if i <> 0 || o <> 1 || e <> 2 then begin
    let temps = ref [] in
    let rec dup_above2 src held =
      let d = u_dup src in
      if d < 0 then begin
        List.iter (fun x -> ignore (raw_close x)) held;
        fail (-d) fn ""
      end else if d > 2 then begin
        List.iter (fun x -> ignore (raw_close x)) held;
        cloexec_set d false;
        d
      end else dup_above2 src (d :: held)
    in
    let source dst src =
      if src = dst || src < 0 || src > 2 then src
      else
        match List.assoc_opt src !temps with
        | Some d -> d
        | None ->
            let d = dup_above2 src [] in
            temps := (src, d) :: !temps;
            d
    in
    let plan =
      List.map (fun (dst, src) -> (dst, src, source dst src))
        [ (0, i); (1, o); (2, e) ]
    in
    List.iter
      (fun (dst, src, eff) -> if src <> dst then dup_to fn eff dst)
      plan;
    List.iter (fun (_, d) -> ignore (raw_close d)) !temps
  end

let rec spawn fn prog args env_opt setsid_flag stdio =
  check_stdio fn prog stdio;
  check_string fn prog;
  Array.iter (check_string fn) args;
  let args = if Array.length args = 0 then [| prog |] else args in
  let env, env_changed =
    match env_opt with
    | Some e -> (e, true)
    | None -> (environment (), !environ_dirty)
  in
  Array.iter (check_string fn) env;
  let real = find_prog fn prog env true in
  (* Fork and the true execve, now that both exist. The backend spawn
     this replaces staged argv in an unchecked 7.9KB area, and ococ's
     first full run met that wall for real: its server environment
     plus a command came to 8,243 bytes and serve died refusing.
     Execve stages a megabyte and takes the environment as a vector,
     so the budget and the /usr/bin/env wrapper both leave. The child
     arranges its own stdio between the fork and the execve, above,
     so the parent's descriptors never move and concurrent spawns
     have nothing shared to cross. *)
  (* No error pipe: the registry's close-on-exec is not the kernel's,
     so the write end would cross the exec and the parent would wait
     for a child that is waiting for input. find_prog already raised
     the ordinary ENOENT and EACCES here; a failure past it is a race
     and exits 127, recorded. *)
  let pid = u_fork () in
  if pid < 0 then fail (-pid) fn prog;
  if pid = 0 then begin
    (* Nothing in here may raise its way out: an uncaught exception
       would print through descriptors that are halfway to being
       the child's, and buffered channels copied by the fork would
       flush a second copy of the parent's output on the way. *)
    (try
       if setsid_flag <> 0 then ignore (u_session 0 0 0);
       redirect_stdio fn stdio;
       List.iter (fun fd -> ignore (raw_close fd)) (cloexec_list ());
       ignore (u_execve real args env (if env_changed then 1 else 0))
     with _ -> ());
    raw_exit 127
  end;
  register_child pid (-1);
  pid

(* The argv spawn still has to build, wrappers and budget included.
   Exec left this code when the true execve landed, environment and
   all; spawn keeps it until the backend's spawn takes stdio and an
   envp of its own. *)
and wrap_argv fn real args env env_changed closings =
  let argv, arg0 =
    if not env_changed && closings = "" then
      (Array.append [| real |] (Array.sub args 1 (Array.length args - 1)),
       if args.(0) = real then "" else args.(0))
    else if closings = "" && args.(0) = real then
      (* /usr/bin/env alone, no shell. This is the ordinary
         execve/create_process_env shape -- argv0 is the program
         path -- and keeping bash out of it keeps the environment
         exact, order included, where bash would add PWD and SHLVL
         and shuffle the rest through its hash table. *)
      (Array.concat [ [| "/usr/bin/env"; "-i" |]; env; args ], "")
    else begin
      (* One bash wrapper covers both jobs the backend leaves us:
         closing the close-on-exec descriptors in the child, and
         execing with the caller's argv0 when it differs from the
         program. /usr/bin/env goes outside it when the environment
         changed, because the program search already happened here
         and [real] is a path. *)
      let wrapped =
        Array.append
          [| "/bin/bash"; "-c";
             closings ^ "exec -a \"$1\" \"$2\" \"${@:3}\""; "bash";
             args.(0); real |]
          (Array.sub args 1 (Array.length args - 1))
      in
      if env_changed then
        (Array.concat [ [| "/usr/bin/env"; "-i" |]; env; wrapped ], "")
      else (wrapped, "")
    end
  in
  let bytes =
    Array.fold_left (fun n s -> n + String.length s + 1) 0 argv
    + String.length arg0 + 1
  in
  let longest =
    Array.fold_left (fun n s -> max n (String.length s)) 0 argv
  in
  if bytes > spawn_budget || Array.length argv > spawn_max_entries
     || longest > spawn_max_entry then
    raise
      (Failure
         ("Unix." ^ fn ^ ": arguments and environment come to "
          ^ string_of_int bytes ^ " bytes in "
          ^ string_of_int (Array.length argv)
          ^ " entries, longest "
          ^ string_of_int longest
          ^ " bytes, past the backend's pty spawn staging caps \
             (4096 entries, 1MiB one string, 4MiB total; bear \
             6dfa456). Refusing rather than handing the backend a \
             vector it answers ERR_NOMEM for"));
  (argv, arg0)

let create_process prog args i o e =
  spawn "create_process" prog args None 0 (i, o, e)

let create_process_env prog args env i o e =
  spawn "create_process" prog args (Some env) 0 (i, o, e)

(* Waiting, by pid, the way the kernel already keeps the books.
   Bear's sa_unix_waitpid is the raw syscall with the negated errno,
   so every shape stock has is the same code here: a named pid
   whether spawn or fork made it, -1 for any child, 0 and negative
   pids for process groups, WNOHANG answering (0, WEXITED 0), and
   WUNTRACED reporting a stop that a second wait will not repeat.
   The old layer polled backend handles and refused groups and
   stops by name; none of that reasoning survives a real exit, and
   the one rule the backend asks for -- do not mix a handle wait
   with a pid wait on the same child, they ECHILD each other -- is
   kept by simply never waiting on a handle again. A stopped child
   stays in the table, because it is still ours to reap. EINTR
   surfaces as stock surfaces it. The call blocks with the runtime
   lock dropped, bracketed in SA around the extern. *)
let waitpid flags pid =
  let opts =
    (if List.mem WNOHANG flags then 1 else 0)
    lor (if List.mem WUNTRACED flags then 2 else 0)
  in
  (* A signal already recorded won't interrupt the wait, and one
     that arrives during it comes back EINTR with the handler not
     yet run, so the poll brackets the syscall: handlers run first,
     and a raising handler wins over the EINTR, as in stock. Pty
     children are ordinary children to the kernel, so the real
     waitpid reaps them too and answers the raw status the pty
     handle used to compress away. *)
  ignore (signal_poll ());
  let r = u_waitpid pid opts in
  if r.(0) = -4 then begin ignore (signal_poll ()); fail 4 "waitpid" "" end;
  if r.(0) < 0 then fail (-r.(0)) "waitpid" "";
  if r.(0) = 0 then (0, WEXITED 0)
  else begin
    let st = status_of_raw r.(1) in
    (match st with
     | WSTOPPED _ -> ()
     | _ ->
         forget_child r.(0);
         update_table pty_children (List.filter (fun (p, _) -> p <> r.(0))));
    (r.(0), st)
  end

let wait () = waitpid [] (-1)

(* kill reaches whatever the kernel lets this process signal: its
   own children however they were made, a process group by negative
   pid, the caller's group by 0, a stranger read out of a service
   file, and itself. That last list is ococ's cleanup paths almost
   verbatim -- the shell tool and the pty engine kill groups their
   setsid children created, and those calls sit inside try-with, so
   the old refusal did not crash them, it quietly left grandchildren
   running. Signal 0 is the kernel's own existence probe now, ESRCH
   and EPERM told apart by the only party that actually knows, which
   retires the /proc reading this function used to do. An abstract
   number no signal has is EINVAL here, as stock answers it; a
   positive number past the table goes to the kernel, which says
   the same thing in its own voice. *)
let kill pid signal =
  let sg = os_signal signal in
  if sg < 0 then fail 22 "kill" "";
  let r = u_kill pid sg in
  if r < 0 then fail (-r) "kill" ""

let system cmd =
  check_string "system" cmd;
  let pid =
    spawn "system" "/bin/sh" [| "/bin/sh"; "-c"; cmd |] None 0 (0, 1, 2)
  in
  snd (waitpid [] pid)

let _exit code = raw_exit code

(* Fork, at last, and it is the real thing rather than an arrangement
   of spawn: the child keeps running this program's code, which is
   what ococ's double-forked migration and its pty daemon need and
   what no spawn could impersonate. The backend applies its own
   after-fork reset in the child -- heap lock, thread globals, rand,
   errno, the main TCB -- our fork exit resets the scheduler beside
   it, and what remains is below. Any thread may fork, and the
   survivor keeps its id, the way stock leaves it; a failure is
   the kernel's errno as a Unix_error, because ococ's migration
   handler catches exactly that and the old Failure took server
   start down instead of degrading the migration. *)
(* What the child must forget. The child table goes: those handles
   are the parent's children, the backend copies its registries as
   they stand, and a stale handle could close a shared descriptor or
   steal a wait the parent is owed. The alarm deadline goes too,
   since the interval timer does not survive a fork. Everything else
   stays, deliberately. Buffered channels keep their bytes, because
   stock fork does not flush and the duplicate output is the
   semantics, checked against 4.14.1; the close-on-exec registry,
   the environment table, the signal dispositions and the socket
   state machine all describe things the child genuinely inherited,
   and exec in the child closing the registered numbers is exactly
   what keeps a forked sqlite3 from holding its siblings' pipes open.
   Select builds its epoll per call, so there is no cached one to
   share. One hazard is recorded rather than solved here: inherited
   finalisers can run in the child as well as the parent, which stock
   also allows.

   Threads other than the caller do not exist in the child, and that
   took until the ococ deep test to bite, because the reset was
   written and never called: the child kept the parent's lock queue
   and its first blocking call waited forever for a thread that was
   not there. The scheduler half now runs inside the fork exit
   itself, before any OCaml runs in the child and on the
   create_process path too. What joins this function is the record
   half, which notes which ids vanished so the channel locks and
   Thread.exit's drain do not park behind them; a user mutex a
   vanished thread held stays locked and joining one still hangs,
   because stock does both. *)
let after_fork_child () =
  thr_after_fork_child ();
  children := [];
  alarm_deadline := 0

let fork () =
  let r = u_fork () in
  if r < 0 then fail (-r) "fork" "";
  if r = 0 then after_fork_child ();
  r

(* Exec in place, on the true execve now. The family first landed on
   exec_command_ext, which a probe round had to find because nobody
   had grepped for it, and that route worked while charging for it:
   the new image saw the original environ, so a changed environment
   rode /usr/bin/env on a command line /proc could read, the whole
   thing counted bytes against an unchecked 7.9KB staging area, and
   a failure the prechecks could not see coming answered a bare 127.
   Bear's sa_unix_execve takes argv and envp as vectors, stages a
   megabyte, and answers the kernel's errno, so the budget, the
   wrappers and the guessing all leave together. That matters most
   in the forked children ococ execs from, where the environment is
   the server's whole environment and sometimes carries injected
   secrets on purpose.

   The prechecks stay, because they decide things execve alone does
   not: the PATH search the p forms owe, ENOEXEC and the bad
   interpreter named before anything closes, and glibc's /bin/sh
   fallback for a script without a shebang. Close-on-exec numbers
   still get closed in this process once the prechecks pass, since
   the registry is ours and the kernel has never heard of it; a
   failure after that point loses those descriptors, which is a race
   or ETXTBSY rather than anything ordinary, and it raises the true
   errno now instead of EUNKNOWNERR 127. Buffered channels are not
   flushed, because stock does not flush them. An unchanged
   environment inherits, an empty array is an empty environment, and
   an empty argv becomes [|prog|], since the exit wants at least one
   entry where stock passes a truly empty argv and almost nothing
   can tell.

   SIGPIPE needs no call here any more. Bear's fc548aa removed the
   backend's startup ignore, and the kernel's own exec rule is
   exactly stock's probed one: a handler resets to the default, an
   ignore crosses whether this program set it or inherited it, and
   the default stays. The reset this layer used to make would now
   break the inherited-ignore case it once could not even see. *)
let exec_format fn prog real search =
  (* ENOEXEC and the interpreter, decided the way the kernel decides
     them, because the exit folds both into 127. An execute-only file
     cannot be read and skips the check, which is the kernel's call
     to make anyway. *)
  let fd, e = raw_open real 1 0 0 in
  if e <> 0 then `Exec
  else begin
    let buf = Bytes.create 256 in
    let n = raw_read fd buf 0 256 in
    ignore (raw_close fd);
    if n < 2 then if search then `Shell else fail 8 fn prog
    else if n >= 4 && Bytes.sub_string buf 0 4 = "\127ELF" then `Exec
    else if Bytes.sub_string buf 0 2 = "#!" then begin
      let line =
        let s = Bytes.sub_string buf 2 (n - 2) in
        match String.index_opt s '\n' with
        | Some i -> String.sub s 0 i
        | None -> s
      in
      let words =
        List.filter (fun w -> w <> "")
          (String.split_on_char ' ' (String.map (fun c -> if c = '\t' then ' ' else c) line))
      in
      (match words with
       | [] -> if search then `Shell else fail 8 fn prog
       | interp :: _ ->
           let fd, e = raw_open interp 0 0 2097152 in
           if e <> 0 then fail e fn prog;
           ignore (raw_close fd);
           `Exec)
    end
    else if search then `Shell
    else fail 8 fn prog
  end

let exec_common fn prog args env_opt search =
  check_string fn prog;
  Array.iter (check_string fn) args;
  let args = if Array.length args = 0 then [| prog |] else args in
  let env, env_changed =
    match env_opt with
    | Some e -> (e, true)
    | None -> (environment (), !environ_dirty)
  in
  Array.iter (check_string fn) env;
  let real = find_prog fn prog env search in
  let real, args =
    match exec_format fn prog real search with
    | `Exec -> (real, args)
    | `Shell ->
        (* glibc's execvp fallback, checked against stock: /bin/sh
           takes the script as its first argument and the caller's
           argv0 is dropped, so $0 is the script path. *)
        ("/bin/sh",
         Array.append [| "/bin/sh"; real |]
           (Array.sub args 1 (Array.length args - 1)))
  in
  List.iter (fun fd -> ignore (raw_close fd)) (cloexec_list ());
  let r = u_execve real args env (if env_changed then 1 else 0) in
  (* Only a failure returns, and now it says which one. *)
  fail (-r) fn prog

let execv prog args = exec_common "execv" prog args None false
let execve prog args env = exec_common "execve" prog args (Some env) false
let execvp prog args = exec_common "execvp" prog args None true
let execvpe prog args env = exec_common "execvpe" prog args (Some env) true
(* A new session, with the process group that comes with it. ococ's
   three sites are all forked children -- the shell registry, the pty
   daemon and its pipe processes -- and the daemon keeps running
   OCaml afterwards, which is why the pending-setsid-at-exec trick
   was never worth building: it would have reported success there and
   done nothing. A process-group leader gets the kernel's EPERM. *)
let setsid () =
  let r = u_session 0 0 0 in
  if r < 0 then fail (-r) "setsid" "" else r

let nice _ = no_exit "nice"
(* ---------- signal masks, timers, waiting ----------

   The handlers themselves live in the runtime and the collector's
   state; this is the Unix surface around them. ococ's own code
   installs exactly one handler, SIGALRM for goal timers in
   cli_wire, and pairs it with alarm, so that pair is the load-
   bearing one here. Masks and the itimers have no ococ sites at
   all. They are written anyway, and honestly, because the exits
   are cheap once sigaction exists and a half-spelled Unix is what
   this file keeps refusing to ship -- but each family rides its
   own capability, so the alarm pair can land the day bear's
   sigaction does, without waiting for the mask exits.

   A frontend-only mask was considered and dropped, and the reason
   is worth keeping. Deferring delivery would carry blocked
   handlers correctly, but a blocked SIGTERM would still kill the
   process, because only the kernel can hold a default disposition.
   That is a quiet difference in exactly the place a program blocks
   signals to be safe, so sigprocmask refuses until the kernel mask
   exit exists. *)

type sigprocmask_command = SIG_SETMASK | SIG_BLOCK | SIG_UNBLOCK

(* A mask is a u64 of bit (signum-1), the kernel's sigset_t first
   word, and it crosses to SA as two halves because bit 63 does not
   fit an OCaml int. Numbers outside 1..64 drop out quietly, which
   is stock's reading, probed: blocking 999, 0 or SIGKILL all
   succeed and change nothing, the last because the kernel itself
   refuses to block it. The answer comes back in descending system
   number with abstract names where they exist, also probed, since
   a caller comparing lists deserves stock's order and not ours. *)
let mask_of_sigs sigs =
  List.fold_left
    (fun (lo, hi) n ->
       let os = os_signal n in
       if os < 1 || os > 64 then (lo, hi)
       else if os <= 32 then (lo lor (1 lsl (os - 1)), hi)
       else (lo, hi lor (1 lsl (os - 33))))
    (0, 0) sigs

let sigs_of_mask lo hi =
  let rec go os acc =
    if os > 64 then acc
    else begin
      let hit =
        if os <= 32 then lo land (1 lsl (os - 1)) <> 0
        else hi land (1 lsl (os - 33)) <> 0
      in
      go (os + 1) (if hit then abstract_signal os :: acc else acc)
    end
  in
  go 1 []

let sigprocmask cmd sigs =
  if not (have_sigmask ()) then no_signal_exit "sigprocmask";
  (* Pending handlers run before the mask moves. A signal the
     backend already recorded is past the kernel's reach, so
     blocking it now cannot hold it, and delivering it first is
     the reading that keeps "blocked means it will not run" true
     from the caller's side of this call. *)
  ignore (signal_poll ());
  let lo, hi = mask_of_sigs sigs in
  let how = match cmd with SIG_BLOCK -> 0 | SIG_UNBLOCK -> 1 | SIG_SETMASK -> 2 in
  let r = u_sigprocmask how lo hi in
  if r.(0) < 0 then fail (-r.(0)) "sigprocmask" "";
  let prev = sigs_of_mask r.(1) r.(2) in
  (* Unblocking can release a signal the kernel was holding, and
     stock runs its handler before the call returns in practice,
     because the next allocation or blocking section polls. Poll
     here and the handler has run by the time the caller looks,
     which is what the probe measured. *)
  ignore (signal_poll ());
  prev

let sigpending () =
  if not (have_sigmask ()) then no_signal_exit "sigpending";
  let r = u_sigpending () in
  if r.(0) < 0 then fail (-r.(0)) "sigpending" "";
  sigs_of_mask r.(1) r.(2)

(* Pause needs no exit of its own, which is a pleasant consequence
   of the polling design: the pending bit stays set until a safe
   point takes it, so there is no wakeup to lose between checking
   and sleeping. Ten-millisecond chunks bound the latency, a
   default-disposition signal kills or stops the process during a
   chunk the way it should, and an ignored one changes nothing.
   The call returns once a handler has run, and a handler that
   raises leaves through the poll. *)
let pause () =
  let rec go () =
    if signal_poll () = 0 then begin
      ignore (u_sleep_ns 10_000_000);
      go ()
    end
  in
  go ()

let sigsuspend sigs =
  if not (have_sigmask ()) then no_signal_exit "sigsuspend";
  let prev = sigprocmask SIG_SETMASK sigs in
  (try pause ()
   with exn -> ignore (sigprocmask SIG_SETMASK prev); raise exn);
  ignore (sigprocmask SIG_SETMASK prev)

type interval_timer = ITIMER_REAL | ITIMER_VIRTUAL | ITIMER_PROF

type interval_timer_status = { it_interval : float; it_value : float }

let itimer_which = function
  | ITIMER_REAL -> 0 | ITIMER_VIRTUAL -> 1 | ITIMER_PROF -> 2

let getitimer t =
  if not (have_itimer ()) then no_signal_exit "getitimer";
  let r = u_itimer 1 (itimer_which t) 0 0 in
  if r.(0) < 0 then fail (-r.(0)) "getitimer" "";
  { it_interval = float_of_int r.(1) /. 1e9;
    it_value = float_of_int r.(2) /. 1e9 }

let setitimer t st =
  if not (have_itimer ()) then no_signal_exit "setitimer";
  (* A negative time is the kernel's EINVAL, probed, and it has to
     be caught here: nanoseconds through int_of_float would hand
     the exit a negative word it might read as enormous. *)
  if st.it_interval < 0.0 || st.it_value < 0.0 then fail 22 "setitimer" "";
  let ns x = int_of_float (x *. 1e9 +. 0.5) in
  let r = u_itimer 0 (itimer_which t) (ns st.it_interval) (ns st.it_value) in
  if r.(0) < 0 then fail (-r.(0)) "setitimer" "";
  { it_interval = float_of_int r.(1) /. 1e9;
    it_value = float_of_int r.(2) /. 1e9 }

(* Alarm is the real itimer with no interval, which is what glibc
   makes of it too. The answer is the time the old timer had left,
   rounded up -- 3.8 seconds left answers 4, and a 0.2-second
   itimer answers 1, both probed. The request is an unsigned
   32-bit count of seconds, because that is what alarm(2) takes
   and stock hands the int straight over: alarm (-1) arms a timer
   for 4294967295 seconds rather than cancelling, which the smoke
   found by evaluating its arguments right to left. cli_wire arms
   and re-arms this around its goal
   timers, so the rounding is not decoration: a caller that reads
   0 as "nothing was pending" would lose a timer that had most of
   a second to run. *)
let alarm n =
  if have_itimer () then begin
    let r = u_itimer 0 0 0 ((n land 4294967295) * 1_000_000_000) in
    if r.(0) < 0 then fail (-r.(0)) "alarm" "";
    (r.(2) + 999_999_999) / 1_000_000_000
  end else if have_signals () then begin
    (* Bear's sa_alarm (dbd7e1a) takes milliseconds, caps at a day
       and doesn't answer the old timer, so the remaining time is
       tracked here: this unit armed every alarm the process has,
       and a deadline in the past simply reads as nothing pending.
       The tracking is exact while alarm is the only timer, which
       it is until the itimer exits land and take this branch over.
       Past a day the exit refuses, and so does this, by name --
       stock would arm it, and quietly arming a day instead would
       fire a timer the program didn't ask for. *)
    let secs = n land 4294967295 in
    if secs > 86400 then
      raise
        (Failure
           ("Unix.alarm: " ^ string_of_int secs
            ^ " seconds is past sa_alarm's one-day cap and the itimer \
               exits aren't in yet (docs/SIGNALS-BEAR.md); refusing \
               rather than arming a shorter timer"));
    let now = u_now_ns () in
    let left = !alarm_deadline - now in
    let prev = if left <= 0 then 0 else (left + 999_999_999) / 1_000_000_000 in
    let r = u_alarm_ms (secs * 1000) in
    if r < 0 then fail (-r) "alarm" "";
    alarm_deadline := (if secs = 0 then 0 else now + secs * 1_000_000_000);
    prev
  end else no_signal_exit "alarm (sa_alarm is the exit it waits on)"

type lock_command = F_ULOCK | F_LOCK | F_TLOCK | F_TEST | F_RLOCK | F_TRLOCK

(* POSIX record locks through bear's sa_unix_lockf, cmd in this
   type's own order. The semantics worth knowing are the kernel's:
   per-process, closing any descriptor for the file releases them,
   fork does not inherit, and re-locking in one process does not
   block against itself. ococ's OAuth refresh holds F_LOCK around
   the credential file, which is exactly this family and not
   flock. *)
let lockf fd cmd len =
  let c =
    match cmd with
    | F_ULOCK -> 0 | F_LOCK -> 1 | F_TLOCK -> 2 | F_TEST -> 3
    | F_RLOCK -> 4 | F_TRLOCK -> 5
  in
  let r = u_lockf fd c len in
  if r < 0 then fail (-r) "lockf" ""

(* ---------- pipes and process channels ---------- *)

(* A real pipe, bear's sa_pipe over pipe2. The socketpair this
   replaces read, wrote and selected correctly, and stayed
   bidirectional: writing to the read end succeeded where stock
   answers EBADF, fstat would have called it a socket, and the
   buffer was a socket buffer rather than 64KB of pipe. Cloexec
   rides in the pipe2 flags, so the flag and the descriptors are
   one act. *)
let pipe ?cloexec () =
  let r = u_pipe (if cloexec = Some true then 524288 else 0) in
  if r.(2) < 0 then fail (-r.(2)) "pipe" "";
  (match cloexec with
   | Some b -> apply_cloexec r.(0) b; apply_cloexec r.(1) b
   | None -> ());
  (r.(0), r.(1))

(* Channels opened on a process remember their pid in tables keyed by
   the channel itself, the way stock's unix.ml does it. *)
let process_in : (in_channel * int) list ref = ref []
let process_out : (out_channel * int) list ref = ref []

let find_pid fn table c =
  let rec go = function
    | [] -> invalid_arg ("Unix." ^ fn ^ ": not a process channel")
    | (x, p) :: r -> if x == c then p else go r
  in
  go !table

let open_process_args_in prog args =
  let r, w = pipe ~cloexec:true () in
  let pid =
    try spawn "create_process" prog args None 0 (0, w, 2)
    with exn -> ignore (raw_close r); ignore (raw_close w); raise exn
  in
  ignore (raw_close w);
  cloexec_set w false;
  let ic = chan_in r in
  process_in := (ic, pid) :: !process_in;
  ic

let open_process_args_out prog args =
  let r, w = pipe ~cloexec:true () in
  let pid =
    try spawn "create_process" prog args None 0 (r, 1, 2)
    with exn -> ignore (raw_close r); ignore (raw_close w); raise exn
  in
  ignore (raw_close r);
  cloexec_set r false;
  let oc = chan_out w in
  process_out := (oc, pid) :: !process_out;
  oc

let open_process_args prog args =
  let ir, iw = pipe ~cloexec:true () in
  let or_, ow = pipe ~cloexec:true () in
  let pid =
    try
      spawn "create_process" prog args None 0 (ir, ow, 2)
    with exn ->
      List.iter (fun d -> ignore (raw_close d); cloexec_set d false)
        [ ir; iw; or_; ow ];
      raise exn
  in
  List.iter (fun d -> ignore (raw_close d); cloexec_set d false) [ ir; ow ];
  let ic = chan_in or_ and oc = chan_out iw in
  process_in := (ic, pid) :: !process_in;
  process_out := (oc, pid) :: !process_out;
  (ic, oc)

let open_process_args_full prog args env =
  let ir, iw = pipe ~cloexec:true () in
  let or_, ow = pipe ~cloexec:true () in
  let er, ew = pipe ~cloexec:true () in
  let pid =
    try
      spawn "create_process" prog args (Some env) 0 (ir, ow, ew)
    with exn ->
      List.iter (fun d -> ignore (raw_close d); cloexec_set d false)
        [ ir; iw; or_; ow; er; ew ];
      raise exn
  in
  List.iter (fun d -> ignore (raw_close d); cloexec_set d false) [ ir; ow; ew ];
  let ic = chan_in or_ and oc = chan_out iw and ec = chan_in er in
  process_in := (ic, pid) :: (ec, pid) :: !process_in;
  process_out := (oc, pid) :: !process_out;
  (ic, oc, ec)

let shell cmd = ("/bin/sh", [| "/bin/sh"; "-c"; cmd |])

let open_process_in cmd =
  let p, a = shell cmd in
  open_process_args_in p a

let open_process_out cmd =
  let p, a = shell cmd in
  open_process_args_out p a

let open_process cmd =
  let p, a = shell cmd in
  open_process_args p a

let open_process_full cmd env =
  let p, a = shell cmd in
  open_process_args_full p a env

let process_in_pid ic = find_pid "process_in_pid" process_in ic
let process_out_pid oc = find_pid "process_out_pid" process_out oc
let process_pid (ic, _) = find_pid "process_pid" process_in ic
let process_full_pid (ic, _, _) = find_pid "process_full_pid" process_in ic

let close_process_in ic =
  let pid = process_in_pid ic in
  close_in ic;
  snd (waitpid [] pid)

let close_process_out oc =
  let pid = process_out_pid oc in
  close_out oc;
  snd (waitpid [] pid)

let close_process (ic, oc) =
  let pid = process_in_pid ic in
  close_out oc;
  close_in ic;
  snd (waitpid [] pid)

let close_process_full (ic, oc, ec) =
  let pid = process_in_pid ic in
  close_out oc;
  close_in ic;
  close_in ec;
  snd (waitpid [] pid)

(* ---------- select ---------- *)

(* select over epoll. The probe is what makes this honest rather
   than hopeful: the timeout lands within a few milliseconds, a bad
   descriptor answers status 2, and the descriptors epoll refuses --
   regular files, directories, /dev/null -- answer 6, which is
   exactly the set stock select calls ready at once. So a refused
   descriptor counts as ready in every set it was asked about, and
   if any are present the wait does not sleep at all. Hangup and
   error events count as readable and writable, as select reports
   them, and exceptional conditions get EPOLLPRI plus errors. A
   descriptor that is not open answers status 2 and is EBADF, as
   stock has it. A signal that lands during the wait is EINTR, as
   stock has it: the backend folds the interruption into zero
   events, and signal_poll right after the wait tells the two
   apart. No frontend gate or slicing: the backend epoll table
   defect that once blinded concurrent waiters is root-fixed in
   the pinned backend (e81e0c6), so select waits directly. *)
let select reads writes excepts timeout =
  let all =
    let add acc fd bit =
      if List.mem_assoc fd acc then
        List.map (fun (f, m) -> if f = fd then (f, m lor bit) else (f, m)) acc
      else acc @ [ (fd, bit) ]
    in
    let acc = List.fold_left (fun a fd -> add a fd 1) [] reads in
    let acc = List.fold_left (fun a fd -> add a fd 4) acc writes in
    List.fold_left (fun a fd -> add a fd 2) acc excepts
  in
  if all = [] then begin
    (* A bare timeout is a sleep, and stock interrupts it the same
       way: the handler runs and EINTR goes up. *)
    if timeout > 0.0 then begin
      ignore (signal_poll ());
      let deadline = u_now_ns () + int_of_float (timeout *. 1e9) in
      let rec go () =
        let left = deadline - u_now_ns () in
        if left > 0 then begin
          ignore (u_sleep_ns (min left 10_000_000));
          if signal_poll () > 0 && u_now_ns () < deadline then
            fail 4 "select" "";
          go ()
        end
      in
      if have_signals () then go ()
      else ignore (u_sleep_ns (int_of_float (timeout *. 1e9)))
    end;
    ([], [], [])
  end else begin
    let fds = Array.of_list (List.map fst all) in
    let wants = Array.of_list (List.map snd all) in
    let tms =
      if timeout < 0.0 then -1
      else int_of_float (timeout *. 1000.0 +. 0.5)
    in
    (* Probe every descriptor with dup before epoll sees them.
       epoll_create allocates a descriptor of its own, and it gets
       the lowest free number, which is exactly a just-closed
       descriptor the caller may be selecting on; ctl then adds
       the epoll instance to itself and answers a status that is
       neither bad-fd nor refused. dup answers EBADF for a closed
       descriptor without keeping anything, so the check happens
       while the number still means what the caller meant. *)
    List.iter
      (fun (fd, _) ->
        if fd < 0 || fd >= 1024 then fail_e EINVAL "select" ""
        else begin
          let d = u_dup fd in
          if d < 0 then fail_e EBADF "select" "" else ignore (raw_close d)
        end)
      all;
    (* A first zero-timeout round finds the descriptors epoll
       refuses, so their readiness does not wait out the timeout. *)
    ignore (signal_poll ());
    let first = u_epoll fds wants 0 in
    let any_refused = Array.exists (fun m -> m < 0) first in
    let masks =
      if any_refused || tms = 0 || Array.exists (fun m -> m > 0) first
      then first
      else begin
        let m = u_epoll fds wants tms in
        (* The poll has to be the very next thing, because any
           allocation in between -- the closure for Array.exists,
           say -- is a safe point that delivers the signal first
           and leaves this count at zero. The smoke caught exactly
           that: the handler had run and select still called it a
           timeout. *)
        let delivered = signal_poll () in
        if Array.exists (fun x -> x <> 0) m then m
        else if delivered > 0 then fail 4 "select" ""
        else m
      end
    in
    (* A bad descriptor is EBADF, and an out-of-range one EINVAL,
       both checked against 4.14.1. The first version of this code
       counted a bad descriptor as ready, on the theory that stock
       select is poll underneath and POLLNVAL is readiness; it
       passed locally because fd 99 happened to be open in the
       development environment, so stock called it ready too, and
       CI, where 99 is closed, caught the difference. Status 2 from
       epoll_ctl is the bad descriptor; status 6 is the refused
       regular file that really does count as ready. *)
    (* -38 is the runtime sentinel for epoll_create itself
       failing -- a host with no epoll at all. That is ENOSYS,
       loud, never the silent empty timeout zero masks gave. *)
    if Array.exists (fun m -> m = -38) masks then fail_e ENOSYS "select" "";
    if Array.exists (fun m -> m = -2) masks then fail_e EBADF "select" "";
    let mask_of fd =
      let rec go i =
        if i >= Array.length fds then 0
        else if fds.(i) = fd then masks.(i)
        else go (i + 1)
      in
      go 0
    in
    let ready bit extra =
      List.filter
        (fun fd ->
          let m = mask_of fd in
          m < 0 || m land (bit lor extra) <> 0)
    in
    (* EPOLLHUP 16 and EPOLLERR 8 read as both readable and
       writable; EPOLLRDHUP is not requested. *)
    (ready 1 24 reads, ready 4 24 writes, ready 2 8 excepts)
  end

(* ---------- time ---------- *)

type process_times = {
  tms_utime : float; tms_stime : float; tms_cutime : float;
  tms_cstime : float;
}

type tm = {
  tm_sec : int; tm_min : int; tm_hour : int; tm_mday : int; tm_mon : int;
  tm_year : int; tm_wday : int; tm_yday : int; tm_isdst : bool;
}

let gettimeofday () = float_of_int (u_now_ns ()) /. 1e9
let time () = floor (gettimeofday ())

(* Sleep runs handlers and still sleeps the whole time, which is
   stock's shape, probed: a SIGWINCH a third of a second into
   sleep 2 ran its handler and the call returned at two seconds,
   while a handler that raises leaves at once. Getting that here
   takes chunks, because the backend's sleep retries EINTR with the
   original timespec and no remainder -- read in its emitter -- so
   one long call would both hide the signal until the end and
   oversleep by however much had already passed. Ten-millisecond
   chunks against a deadline keep the duration exact and bound the
   handler latency; the note asks bear for a sleep that answers
   EINTR, which deletes the chunks. Without the signal exits the
   single call stays, oversleep and all, because no handler can
   exist to interrupt it -- only a default-disposition signal can,
   and that one kills or stops the process rather than returning. *)
let sleep_ns_total ns =
  if ns > 0 then
    if have_signals () then begin
      ignore (signal_poll ());
      let deadline = u_now_ns () + ns in
      let rec go () =
        let left = deadline - u_now_ns () in
        if left > 0 then begin
          ignore (u_sleep_ns (min left 10_000_000));
          ignore (signal_poll ());
          go ()
        end
      in
      go ()
    end else ignore (u_sleep_ns ns)

let sleepf t = if t > 0.0 then sleep_ns_total (int_of_float (t *. 1e9))

let sleep n = if n > 0 then sleep_ns_total (n * 1_000_000_000)

(* CPU times from /proc/self/stat, fields 14 to 17, in clock ticks.
   USER_HZ is 100 on every Linux this backend targets. The comm
   field can hold spaces and parentheses, so the parse starts after
   the last close paren, the way every correct reader of this file
   does it. *)
let times () =
  match read_whole_opt "/proc/self/stat" with
  | None -> { tms_utime = 0.0; tms_stime = 0.0; tms_cutime = 0.0;
              tms_cstime = 0.0 }
  | Some s ->
      let i = try String.rindex s ')' with Not_found -> 0 in
      let rest = String.sub s (i + 1) (String.length s - i - 1) in
      let f =
        Array.of_list
          (List.filter (fun w -> w <> "") (String.split_on_char ' ' rest))
      in
      (* f.(0) is field 3, the state, so utime is f.(11). *)
      let t k =
        if k < Array.length f then
          float_of_int (int_of_string_opt f.(k) |> Option.value ~default:0)
          /. 100.0
        else 0.0
      in
      { tms_utime = t 11; tms_stime = t 12; tms_cutime = t 13;
        tms_cstime = t 14 }

(* The calendar, Howard Hinnant's civil algorithms, which are exact
   for every year an int can hold and need no tables. Days count
   from 1970-01-01, a Thursday. *)
let floor_div a b =
  let q = a / b in
  if a mod b <> 0 && (a < 0) <> (b < 0) then q - 1 else q

let days_from_civil y m d =
  let y = if m <= 2 then y - 1 else y in
  let era = floor_div y 400 in
  let yoe = y - era * 400 in
  let mp = if m > 2 then m - 3 else m + 9 in
  let doy = (153 * mp + 2) / 5 + d - 1 in
  let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy in
  era * 146097 + doe - 719468

let civil_from_days z =
  let z = z + 719468 in
  let era = floor_div z 146097 in
  let doe = z - era * 146097 in
  let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365 in
  let y = yoe + era * 400 in
  let doy = doe - (365 * yoe + yoe / 4 - yoe / 100) in
  let mp = (5 * doy + 2) / 153 in
  let d = doy - (153 * mp + 2) / 5 + 1 in
  let m = if mp < 10 then mp + 3 else mp - 9 in
  ((if m <= 2 then y + 1 else y), m, d)

let tm_of_seconds secs isdst =
  let days = floor_div secs 86400 in
  let rem = secs - days * 86400 in
  let y, m, d = civil_from_days days in
  { tm_sec = rem mod 60; tm_min = rem / 60 mod 60; tm_hour = rem / 3600;
    tm_mday = d; tm_mon = m - 1; tm_year = y - 1900;
    tm_wday = ((days + 4) mod 7 + 7) mod 7;
    tm_yday = days - days_from_civil y 1 1; tm_isdst = isdst }

let seconds_of_tm t =
  (* Months and days normalize the way mktime promises: month 12 is
     next January, day 40 of October is 9 November, and seconds
     past 59 simply carry. *)
  let y = t.tm_year + 1900 + floor_div t.tm_mon 12 in
  let m = t.tm_mon - floor_div t.tm_mon 12 * 12 + 1 in
  days_from_civil y m 1 * 86400 + (t.tm_mday - 1) * 86400
  + t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec

let gmtime t = tm_of_seconds (int_of_float (floor t)) false

(* Local time, for real. sa_std has no time zone at all, and ococ
   calls localtime in fourteen files and sets TZ around mktime to
   convert in a named zone, so a UTC shrug would be wrong in ways
   its tests would catch at once. This reads the same data glibc
   reads: TZif files from /usr/share/zoneinfo and /etc/localtime,
   versions 1 to 3, plus POSIX TZ strings for the shapes people
   actually set. What it does not do is the TZif footer rule for
   years past the last transition -- the last type simply holds,
   which is wrong for 2040 in a zone with daylight time and right
   for everything ococ asks about -- and a TZ it cannot parse falls
   back to UTC, which is glibc's own habit for garbage. The cache
   keys on the TZ string, so ococ's putenv TZ, convert, restore
   dance works and does not re-read the file each time. *)

type zone =
  | Zone_fixed of int * bool
  | Zone_tzif of (int * int * bool) array * (int * bool)
    (* transitions as (utc second, offset, isdst), and the type
       that holds before the first one *)
  | Zone_posix of posix_zone

and posix_zone = {
  pz_std : int; pz_dst : int option;
  pz_start : (int * int * int * int) option;
  pz_end : (int * int * int * int) option;
  (* a rule is (kind, a, b, seconds of day): kind 0 is Mm.w.d with
     a = month*100 + week*10 + weekday, kind 1 is Jn, kind 2 is the
     zero-based day of year *)
}

let be32 s i =
  let b k = Char.code s.[i + k] in
  let v = (b 0 lsl 24) lor (b 1 lsl 16) lor (b 2 lsl 8) lor b 3 in
  if v >= 0x80000000 then v - 0x100000000 else v

let be64 s i =
  let hi = be32 s i and lo = be32 s (i + 4) in
  hi * 4294967296 + (if lo < 0 then lo + 4294967296 else lo)

let parse_tzif s =
  let n = String.length s in
  if n < 44 || String.sub s 0 4 <> "TZif" then None
  else begin
    let counts off =
      (be32 s (off + 20), be32 s (off + 24), be32 s (off + 28),
       be32 s (off + 32), be32 s (off + 36), be32 s (off + 40))
    in
    let block_size wide (isut, isstd, leap, timec, typec, charc) =
      timec * (if wide then 8 else 4) + timec + typec * 6 + charc
      + leap * (if wide then 12 else 8) + isstd + isut
    in
    let version = s.[4] in
    let off, wide =
      if version = '\000' then (0, false)
      else (44 + block_size false (counts 0), true)
    in
    if off + 44 > n then None
    else begin
      let _, _, _, timec, typec, _ = counts off in
      let p = off + 44 in
      let trans =
        Array.init timec (fun i ->
            if wide then be64 s (p + i * 8) else be32 s (p + i * 4))
      in
      let p = p + timec * (if wide then 8 else 4) in
      let idx = Array.init timec (fun i -> Char.code s.[p + i]) in
      let p = p + timec in
      let types =
        Array.init typec (fun i ->
            (be32 s (p + i * 6), Char.code s.[p + i * 6 + 4] <> 0))
      in
      if typec = 0 then Some (Zone_fixed (0, false))
      else if timec = 0 then Some (Zone_fixed (fst types.(0), snd types.(0)))
      else begin
        (* Before the first transition glibc uses the first standard
           type that is not a daylight one, or the first type. *)
        let before =
          match Array.find_opt (fun (_, d) -> not d) types with
          | Some t -> t
          | None -> types.(0)
        in
        Some
          (Zone_tzif
             (Array.init timec (fun i ->
                  let o, d = types.(idx.(i)) in
                  (trans.(i), o, d)),
              before))
      end
    end
  end

(* POSIX TZ: STDoffset[DST[offset][,start[/time],end[/time]]]. The
   offset is what you add to local time to get UTC, so its sign is
   backwards from intuition and from TZif, which is the classic trap
   in this format. *)
let parse_posix_tz s =
  let n = String.length s in
  let pos = ref 0 in
  let peek () = if !pos < n then Some s.[!pos] else None in
  let name () =
    match peek () with
    | Some '<' ->
        incr pos;
        let st = !pos in
        while !pos < n && s.[!pos] <> '>' do incr pos done;
        let r = String.sub s st (!pos - st) in
        if !pos < n then incr pos;
        if r = "" then None else Some r
    | _ ->
        let st = !pos in
        while
          !pos < n
          && (let c = s.[!pos] in
              (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z'))
        do incr pos done;
        if !pos - st >= 3 then Some (String.sub s st (!pos - st)) else None
  in
  let number () =
    let st = !pos in
    while !pos < n && s.[!pos] >= '0' && s.[!pos] <= '9' do incr pos done;
    if !pos = st then None
    else int_of_string_opt (String.sub s st (!pos - st))
  in
  let hms () =
    let sign =
      match peek () with
      | Some '-' -> incr pos; -1
      | Some '+' -> incr pos; 1
      | _ -> 1
    in
    match number () with
    | None -> None
    | Some h ->
        let part () =
          if peek () = Some ':' then begin
            incr pos;
            Option.value ~default:0 (number ())
          end else 0
        in
        let m = part () in
        let sec = part () in
        Some (sign * (h * 3600 + m * 60 + sec))
  in
  let rule () =
    let base =
      match peek () with
      | Some 'M' ->
          incr pos;
          (match number () with
           | Some m ->
               if peek () = Some '.' then incr pos;
               let w = Option.value ~default:1 (number ()) in
               if peek () = Some '.' then incr pos;
               let d = Option.value ~default:0 (number ()) in
               Some (0, m * 100 + w * 10 + d, 0)
           | None -> None)
      | Some 'J' ->
          incr pos;
          Option.map (fun d -> (1, d, 0)) (number ())
      | _ -> Option.map (fun d -> (2, d, 0)) (number ())
    in
    match base with
    | None -> None
    | Some (k, a, b) ->
        let t =
          if peek () = Some '/' then begin
            incr pos;
            Option.value ~default:7200 (hms ())
          end else 7200
        in
        Some (k, a, b, t)
  in
  match name () with
  | None -> None
  | Some _ -> (
      match hms () with
      | None -> None
      | Some off ->
          let std = -off in
          if !pos >= n then Some (Zone_fixed (std, false))
          else
            match name () with
            | None -> Some (Zone_fixed (std, false))
            | Some _ ->
                let dst =
                  match (if !pos < n && s.[!pos] <> ',' then hms () else None) with
                  | Some o -> -o
                  | None -> std + 3600
                in
                let start, end_ =
                  if peek () = Some ',' then begin
                    incr pos;
                    let a = rule () in
                    if peek () = Some ',' then incr pos;
                    (a, rule ())
                  end else
                    (* No rules given: glibc falls back to its default
                       daylight dates, which are the current US ones
                       in practice. *)
                    (Some (0, 320, 0, 7200), Some (0, 1110, 0, 7200))
                in
                Some
                  (Zone_posix
                     { pz_std = std; pz_dst = Some dst; pz_start = start;
                       pz_end = end_ }))

let zone_cache : (string * zone) list ref = ref []

let load_zone tz =
  match List.assoc_opt tz !zone_cache with
  | Some z -> z
  | None ->
      let z =
        if tz = "\000unset" then
          match Option.bind (read_whole_opt "/etc/localtime") parse_tzif with
          | Some z -> z
          | None -> Zone_fixed (0, false)
        else if tz = "" then Zone_fixed (0, false)
        else begin
          let t =
            if String.length tz > 0 && tz.[0] = ':' then
              String.sub tz 1 (String.length tz - 1)
            else tz
          in
          let files =
            if String.length t > 0 && t.[0] = '/' then [ t ]
            else [ "/usr/share/zoneinfo/" ^ t; "/usr/share/zoneinfo/posix/" ^ t ]
          in
          match
            List.find_map
              (fun f -> Option.bind (read_whole_opt f) parse_tzif)
              files
          with
          | Some z -> z
          | None -> (
              match parse_posix_tz t with
              | Some z -> z
              | None -> Zone_fixed (0, false))
        end
      in
      zone_cache := (tz, z) :: !zone_cache;
      z

let current_zone () =
  load_zone (match List.assoc_opt "TZ" !environ with
             | Some t -> t
             | None -> "\000unset")

(* The UTC second a POSIX rule fires in a given year, given the
   offset in force just before it. *)
let rule_second year (kind, a, _, tod) offset_before =
  let leap = year mod 4 = 0 && (year mod 100 <> 0 || year mod 400 = 0) in
  let day =
    if kind = 0 then begin
      let m = a / 100 and w = a / 10 mod 10 and wd = a mod 10 in
      let first = days_from_civil year m 1 in
      let first_wd = ((first + 4) mod 7 + 7) mod 7 in
      let d = first + ((wd - first_wd + 7) mod 7) + (w - 1) * 7 in
      let _, m2, _ = civil_from_days d in
      if m2 <> m then d - 7 else d
    end else if kind = 1 then
      days_from_civil year 1 1 + a - 1 + (if leap && a > 59 then 1 else 0)
    else days_from_civil year 1 1 + a
  in
  day * 86400 + tod - offset_before

let fst3 (a, _, _) = a

let zone_offset z secs =
  match z with
  | Zone_fixed (o, d) -> (o, d)
  | Zone_tzif (trans, before) ->
      let rec go lo hi =
        if lo >= hi then lo
        else begin
          let mid = (lo + hi + 1) / 2 in
          let t, _, _ = trans.(mid - 1) in
          if t <= secs then go mid hi else go lo (mid - 1)
        end
      in
      let i = go 0 (Array.length trans) in
      if i = 0 then before
      else begin
        let _, o, d = trans.(i - 1) in
        (o, d)
      end
  | Zone_posix p -> (
      match (p.pz_dst, p.pz_start, p.pz_end) with
      | Some dst, Some start, Some end_ ->
          let y, _, _ =
            civil_from_days (floor_div (secs + p.pz_std) 86400)
          in
          (* Southern zones start daylight time late in the year and
             end it early, so both neighbouring years get a say and
             the latest transition at or before the moment wins. *)
          let events =
            List.concat_map
              (fun yy ->
                [ (rule_second yy start p.pz_std, dst, true);
                  (rule_second yy end_ dst, p.pz_std, false) ])
              [ y - 1; y; y + 1 ]
          in
          let past = List.filter (fun (t, _, _) -> t <= secs) events in
          (match
             List.fold_left
               (fun acc e ->
                 match acc with
                 | None -> Some e
                 | Some (t, _, _) -> if fst3 e >= t then Some e else acc)
               None past
           with
           | Some (_, o, d) -> (o, d)
           | None -> (p.pz_std, false))
      | _ -> (p.pz_std, false))

let localtime t =
  let secs = int_of_float (floor t) in
  let o, d = zone_offset (current_zone ()) secs in
  tm_of_seconds (secs + o) d

(* mktime with tm_isdst ignored, as stock does it. The gap and the
   repeated hour were checked against glibc directly: a time in the
   spring gap comes back an hour later in daylight time, and a
   repeated autumn time resolves to the standard-time reading. Both
   fall out of preferring the standard offset when it is consistent,
   and keeping it when neither is. *)
let mktime t =
  let naive = seconds_of_tm t in
  let z = current_zone () in
  let cands =
    List.sort_uniq compare
      (List.map
         (fun d -> zone_offset z (naive + d))
         [ -172800; -86400; 0; 86400; 172800 ])
  in
  let consistent (o, d) =
    let o2, d2 = zone_offset z (naive - o) in
    o2 = o && d2 = d
  in
  let chosen =
    match List.find_opt (fun c -> (not (snd c)) && consistent c) cands with
    | Some c -> c
    | None -> (
        match List.find_opt consistent cands with
        | Some c -> c
        | None -> (
            match List.find_opt (fun c -> not (snd c)) cands with
            | Some c -> c
            | None -> (0, false)))
  in
  let secs = naive - fst chosen in
  (float_of_int secs, localtime (float_of_int secs))

(* ---------- user and group ---------- *)

let getuid () = (u_ids ()).(2)
let getgid () = (u_ids ()).(3)

(* Effective ids and supplementary groups come from /proc/self/status,
   which carries real, effective, saved and filesystem ids in that
   order. *)
let status_fields key =
  match read_whole_opt "/proc/self/status" with
  | None -> []
  | Some s ->
      let lines = String.split_on_char '\n' s in
      (match
         List.find_opt
           (fun l ->
             String.length l > String.length key
             && String.sub l 0 (String.length key) = key)
           lines
       with
       | None -> []
       | Some l ->
           List.filter_map int_of_string_opt
             (String.split_on_char ' '
                (String.map (fun c -> if c = '\t' then ' ' else c) l)))

let geteuid () =
  match status_fields "Uid:" with _ :: e :: _ -> e | _ -> getuid ()

let getegid () =
  match status_fields "Gid:" with _ :: e :: _ -> e | _ -> getgid ()

let getgroups () = Array.of_list (status_fields "Groups:")

type passwd_entry = {
  pw_name : string; pw_passwd : string; pw_uid : int; pw_gid : int;
  pw_gecos : string; pw_dir : string; pw_shell : string;
}

type group_entry = {
  gr_name : string; gr_passwd : string; gr_gid : int;
  gr_mem : string array;
}

(* /etc/passwd and /etc/group, parsed directly. The deviation is
   plain: an account that only exists in LDAP or SSSD is invisible
   here, because there is no NSS in a program that does not link
   libc. A missing entry raises Not_found, as stock does. *)
let passwd_entries () =
  match read_whole_opt "/etc/passwd" with
  | None -> []
  | Some s ->
      List.filter_map
        (fun l ->
          match String.split_on_char ':' l with
          | [ name; pw; uid; gid; gecos; dir; shell ] ->
              (match (int_of_string_opt uid, int_of_string_opt gid) with
               | Some u, Some g ->
                   Some { pw_name = name; pw_passwd = pw; pw_uid = u;
                          pw_gid = g; pw_gecos = gecos; pw_dir = dir;
                          pw_shell = shell }
               | _ -> None)
          | _ -> None)
        (String.split_on_char '\n' s)

let group_entries () =
  match read_whole_opt "/etc/group" with
  | None -> []
  | Some s ->
      List.filter_map
        (fun l ->
          match String.split_on_char ':' l with
          | [ name; pw; gid; mem ] ->
              Option.map
                (fun g ->
                  { gr_name = name; gr_passwd = pw; gr_gid = g;
                    gr_mem =
                      (if mem = "" then [||]
                       else Array.of_list (String.split_on_char ',' mem)) })
                (int_of_string_opt gid)
          | _ -> None)
        (String.split_on_char '\n' s)

let getpwnam name =
  match List.find_opt (fun e -> e.pw_name = name) (passwd_entries ()) with
  | Some e -> e
  | None -> raise Not_found

let getpwuid uid =
  match List.find_opt (fun e -> e.pw_uid = uid) (passwd_entries ()) with
  | Some e -> e
  | None -> raise Not_found

let getgrnam name =
  match List.find_opt (fun e -> e.gr_name = name) (group_entries ()) with
  | Some e -> e
  | None -> raise Not_found

let getgrgid gid =
  match List.find_opt (fun e -> e.gr_gid = gid) (group_entries ()) with
  | Some e -> e
  | None -> raise Not_found

let getlogin () =
  (* getlogin_r, in outcome: the kernel's login uid names the user,
     and a process with no login session -- a container, a cron job,
     this harness -- gets ENOENT rather than a guess from the
     environment, which is what stock raised here. *)
  match read_whole_opt "/proc/self/loginuid" with
  | Some s -> (
      match int_of_string_opt (String.trim s) with
      | Some u when u >= 0 && u < 4294967295 -> (getpwuid u).pw_name
      | _ -> fail 2 "getlogin" "")
  | None -> fail 2 "getlogin" ""

(* The backend's hostname exit segfaults -- utsname is 390 bytes and
   its frame is 256, read out of the code after the probe died -- so
   the kernel's own file answers instead. *)
let gethostname () =
  match read_whole_opt "/proc/sys/kernel/hostname" with
  | Some s -> String.trim s
  | None -> fail 2 "gethostname" ""

(* ---------- internet addresses ---------- *)

(* An address is its bytes plus a family flag: four bytes for IPv4,
   sixteen for IPv6. Stock's inet_addr is abstract and compared
   structurally in practice, so a plain record keeps equality
   working the way callers expect. *)
type inet_addr = { ia_v6 : bool; ia_bytes : string }

let inet_addr_any = { ia_v6 = false; ia_bytes = "\000\000\000\000" }
let inet_addr_loopback = { ia_v6 = false; ia_bytes = "\127\000\000\001" }
let inet6_addr_any = { ia_v6 = true; ia_bytes = String.make 16 '\000' }
let inet6_addr_loopback =
  { ia_v6 = true; ia_bytes = String.make 15 '\000' ^ "\001" }

let is_inet6_addr a = a.ia_v6

let parse_ipv4 s =
  match String.split_on_char '.' s with
  | [ a; b; c; d ] ->
      let p x =
        match int_of_string_opt x with
        | Some n when n >= 0 && n <= 255 && x <> "" -> Some n
        | _ -> None
      in
      (match (p a, p b, p c, p d) with
       | Some a, Some b, Some c, Some d ->
           Some (String.init 4 (fun i -> Char.chr [| a; b; c; d |].(i)))
       | _ -> None)
  | _ -> None

let parse_ipv6 s =
  let hex w =
    if w = "" || String.length w > 4 then None
    else
      let v = ref 0 and ok = ref true in
      String.iter
        (fun c ->
          let d =
            if c >= '0' && c <= '9' then Char.code c - 48
            else if c >= 'a' && c <= 'f' then Char.code c - 87
            else if c >= 'A' && c <= 'F' then Char.code c - 55
            else -1
          in
          if d < 0 then ok := false else v := !v * 16 + d)
        w;
      if !ok then Some !v else None
  in
  (* An embedded IPv4 tail counts as two groups. *)
  let groups part =
    if part = "" then Some []
    else begin
      let ws = String.split_on_char ':' part in
      let rec go = function
        | [] -> Some []
        | [ w ] when String.contains w '.' -> (
            match parse_ipv4 w with
            | None -> None
            | Some b ->
                Some [ (Char.code b.[0] lsl 8) lor Char.code b.[1];
                       (Char.code b.[2] lsl 8) lor Char.code b.[3] ])
        | w :: r -> (
            match (hex w, go r) with
            | Some g, Some rest -> Some (g :: rest)
            | _ -> None)
      in
      go ws
    end
  in
  let rec find_double i =
    if i + 1 >= String.length s then None
    else if s.[i] = ':' && s.[i + 1] = ':' then Some i
    else find_double (i + 1)
  in
  let gs =
    match find_double 0 with
    | None -> groups s
    | Some i -> (
        match
          (groups (String.sub s 0 i),
           groups (String.sub s (i + 2) (String.length s - i - 2)))
        with
        | Some a, Some b when List.length a + List.length b <= 7 ->
            Some (a @ List.init (8 - List.length a - List.length b) (fun _ -> 0) @ b)
        | _ -> None)
  in
  match gs with
  | Some g when List.length g = 8 ->
      let a = Array.of_list g in
      Some
        (String.init 16 (fun i ->
             Char.chr
               (if i mod 2 = 0 then a.(i / 2) lsr 8 else a.(i / 2) land 255)))
  | _ -> None

let inet_addr_of_string s =
  if String.contains s ':' then
    match parse_ipv6 s with
    | Some b -> { ia_v6 = true; ia_bytes = b }
    | None -> raise (Failure "inet_addr_of_string")
  else
    match parse_ipv4 s with
    | Some b -> { ia_v6 = false; ia_bytes = b }
    | None -> raise (Failure "inet_addr_of_string")

(* Printing follows inet_ntop: dotted quad for IPv4, and for IPv6
   the longest run of zero groups (two or more, first one on a tie)
   collapses to ::. ococ compares these strings, so the details are
   not decoration. *)
let string_of_inet_addr a =
  if a.ia_v6 && String.sub a.ia_bytes 0 12 = "\000\000\000\000\000\000\000\000\000\000\255\255"
  then
    (* inet_ntop prints the IPv4-mapped range in dotted form. *)
    "::ffff:"
    ^ String.concat "."
        (List.init 4 (fun i -> string_of_int (Char.code a.ia_bytes.[12 + i])))
  else if not a.ia_v6 then
    String.concat "."
      (List.init 4 (fun i -> string_of_int (Char.code a.ia_bytes.[i])))
  else begin
    let g =
      Array.init 8 (fun i ->
          (Char.code a.ia_bytes.[2 * i] lsl 8)
          lor Char.code a.ia_bytes.[2 * i + 1])
    in
    let best = ref (-1) and best_len = ref 0 in
    let i = ref 0 in
    while !i < 8 do
      if g.(!i) = 0 then begin
        let j = ref !i in
        while !j < 8 && g.(!j) = 0 do incr j done;
        if !j - !i > !best_len then begin
          best := !i;
          best_len := !j - !i
        end;
        i := !j
      end else incr i
    done;
    let hex n =
      if n = 0 then "0"
      else begin
        let digits = "0123456789abcdef" in
        let rec go n acc =
          if n = 0 then acc else go (n / 16) (String.make 1 digits.[n mod 16] ^ acc)
        in
        go n ""
      end
    in
    let buf = Buffer.create 40 in
    let i = ref 0 in
    while !i < 8 do
      if !i = !best && !best_len >= 2 then begin
        Buffer.add_string buf "::";
        i := !i + !best_len;
        if !i >= 8 then i := 8
      end else begin
        if Buffer.length buf > 0
           && Buffer.nth buf (Buffer.length buf - 1) <> ':'
        then Buffer.add_char buf ':';
        Buffer.add_string buf (hex g.(!i));
        incr i
      end
    done;
    let s = Buffer.contents buf in
    if s = "" then "::" else s
  end

(* ---------- sockets ---------- *)

type socket_domain = PF_UNIX | PF_INET | PF_INET6
type socket_type = SOCK_STREAM | SOCK_DGRAM | SOCK_RAW | SOCK_SEQPACKET
type sockaddr = ADDR_UNIX of string | ADDR_INET of inet_addr * int
type shutdown_command = SHUTDOWN_RECEIVE | SHUTDOWN_SEND | SHUTDOWN_ALL
type msg_flag = MSG_OOB | MSG_DONTROUTE | MSG_PEEK

let domain_of_sockaddr = function
  | ADDR_UNIX _ -> PF_UNIX
  | ADDR_INET (a, _) -> if a.ia_v6 then PF_INET6 else PF_INET

(* The state machine the backend forces. There is no raw stream
   socket exit -- raw_socket refuses SOCK_STREAM outright, probed --
   and tcp_listen is socket, SO_REUSEADDR, bind and listen in one
   breath. So socket() hands back a real descriptor (one end of a
   socketpair, so the number is genuinely the caller's and select
   and close behave), options set before bind are remembered, and
   bind or connect materializes the true socket and dups it onto
   that same number. From then on the descriptor is the kernel's
   socket and everything -- read, write, select, peek, sockopts --
   is direct.

   What this loses, plainly: errors from the combined exits arrive
   as compressed statuses with no errno, so EADDRINUSE and
   ECONNREFUSED both come back 6 and this layer names the likely one
   in context; listen's backlog is the backend's 128 whatever was
   asked; SO_REUSEADDR is always on for a TCP listener; and a
   nonblocking connect completes synchronously instead of answering
   EINPROGRESS, which ococ's one such caller tolerates but which
   turns its connect deadline into the kernel's. Raw socket, bind,
   listen, accept and connect exits with sa_last_errno would delete
   this whole section, and they are asked for that way. *)
type sock_state = {
  sk_domain : socket_domain;
  mutable sk_bound : sockaddr option;
  mutable sk_peer : sockaddr option;
  mutable sk_listening : bool;
  mutable sk_real : bool;
  mutable sk_opts : (int * int * int) list;   (* level, opt, value *)
  mutable sk_times : (int * float) list;
  mutable sk_nonblock : bool;
}

let sockets : (int * sock_state) list ref = ref []

let sock_of fd = List.assoc_opt fd !sockets

let remember_sock fd st =
  update_table sockets (fun old -> (fd, st) :: List.filter (fun (f, _) -> f <> fd) old)

let fresh_state domain =
  { sk_domain = domain; sk_bound = None; sk_peer = None;
    sk_listening = false; sk_real = false; sk_opts = []; sk_times = [];
    sk_nonblock = false }

let socket ?cloexec domain kind _protocol =
  if kind <> SOCK_STREAM then
    no_exit "socket with a kind other than SOCK_STREAM";
  let r = u_pair () in
  if r.(2) <> 0 then fail 24 "socket" "";
  ignore (raw_close r.(1));
  remember_sock r.(0) (fresh_state domain);
  (match cloexec with Some b -> apply_cloexec r.(0) b | None -> ());
  r.(0)

let socketpair ?cloexec domain kind _protocol =
  if domain <> PF_UNIX || kind <> SOCK_STREAM then
    no_exit "socketpair outside PF_UNIX stream";
  let r = u_pair () in
  if r.(2) <> 0 then fail 24 "socketpair" "";
  List.iter
    (fun fd ->
      let st = fresh_state PF_UNIX in
      st.sk_real <- true;
      remember_sock fd st)
    [ r.(0); r.(1) ];
  (match cloexec with
   | Some b -> apply_cloexec r.(0) b; apply_cloexec r.(1) b
   | None -> ());
  (r.(0), r.(1))

(* Compressed net statuses, read in context. The backend's mapper
   knows a handful of errnos -- 2 bad handle, 3 not found, 4
   permission, 8 not a terminal -- and folds everything else into 6,
   which is where EADDRINUSE and ECONNREFUSED both land. *)
let net_fail fn arg status likely =
  match status with
  | 2 -> fail 9 fn arg
  | 3 -> fail 2 fn arg
  | 4 -> fail 13 fn arg
  | 1 -> fail 22 fn arg
  | _ -> fail likely fn arg

let apply_pending fd st =
  List.iter
    (fun (level, opt, v) -> ignore (u_sockopt_int 1 fd level opt v))
    st.sk_opts;
  List.iter
    (fun (opt, t) ->
      let sec = int_of_float t in
      let usec = int_of_float ((t -. float_of_int sec) *. 1e6) in
      ignore (u_sockopt_time fd opt sec usec))
    st.sk_times;
  if st.sk_nonblock || List.mem fd !nonblock_fds then ignore (u_nonblock fd 1)

let materialize fn fd st real_fd =
  (* dup2 clears close-on-exec on the target, and dup_to drops the
     registry entry to match, so a flag set on the placeholder
     (set_close_on_exec before bind, the ordinary listener shape)
     has to be carried across by hand, like nonblock in
     apply_pending. Without this the listener leaked into every
     child the kernel exec'd and fdinfo showed no O_CLOEXEC. *)
  let clo = List.mem fd (cloexec_list ()) in
  if real_fd <> fd then begin
    dup_to fn real_fd fd;
    ignore (raw_close real_fd)
  end;
  if clo then apply_cloexec fd true;
  st.sk_real <- true;
  apply_pending fd st

let bind fd addr =
  match sock_of fd with
  | None -> fail 88 "bind" ""
  | Some st ->
      if st.sk_real then fail 22 "bind" "";
      (match addr with
       | ADDR_UNIX path ->
           check_path "bind" path;
           if String.length path >= 108 then fail 36 "bind" path;
           let r = u_unix_listen path in
           if r.(1) <> 0 then net_fail "bind" path r.(1) 98;
           st.sk_bound <- Some addr;
           st.sk_listening <- true;
           materialize "bind" fd st r.(0)
       | ADDR_INET (a, port) ->
           let host = string_of_inet_addr a in
           let r = u_tcp_listen host port in
           if r.(2) <> 0 then net_fail "bind" "" r.(2) 98;
           st.sk_bound <- Some (ADDR_INET (a, r.(1)));
           st.sk_listening <- true;
           materialize "bind" fd st r.(0))

(* listen has already happened inside bind, because the combined
   exit does not offer the two apart. The backlog asked for is not
   the backlog in force -- the backend passes 128 -- and a socket
   that was never bound still deserves EINVAL. *)
let listen fd _backlog =
  match sock_of fd with
  | Some st when st.sk_listening -> ()
  | Some _ -> fail 22 "listen" ""
  | None -> fail 88 "listen" ""

let connect fd addr =
  match sock_of fd with
  | None -> fail 88 "connect" ""
  | Some st ->
      if st.sk_real then fail 106 "connect" "";
      (match addr with
       | ADDR_UNIX path ->
           check_path "connect" path;
           let r = u_unix_connect path in
           if r.(1) <> 0 then net_fail "connect" path r.(1) 111;
           st.sk_peer <- Some addr;
           materialize "connect" fd st r.(0)
       | ADDR_INET (a, port) ->
           let r = u_tcp_connect (string_of_inet_addr a) port in
           if r.(1) <> 0 then net_fail "connect" "" r.(1) 111;
           st.sk_peer <- Some addr;
           materialize "connect" fd st r.(0))

let parse_peer s =
  (* "a.b.c.d:port" or "[v6]:port", the backend's own formatting. *)
  try
    if String.length s > 0 && s.[0] = '[' then begin
      let i = String.index s ']' in
      let host = String.sub s 1 (i - 1) in
      let port =
        int_of_string (String.sub s (i + 2) (String.length s - i - 2))
      in
      Some (ADDR_INET (inet_addr_of_string host, port))
    end else begin
      let i = String.rindex s ':' in
      let host = String.sub s 0 i in
      let port =
        int_of_string (String.sub s (i + 1) (String.length s - i - 1))
      in
      Some (ADDR_INET (inet_addr_of_string host, port))
    end
  with _ -> None

let accept ?cloexec fd =
  match sock_of fd with
  | None -> fail 88 "accept" ""
  | Some st ->
      if not st.sk_listening then fail 22 "accept" "";
      let kind = if st.sk_domain = PF_UNIX then 1 else 0 in
      let r, peer = u_accept kind fd in
      if r.(1) <> 0 then net_fail "accept" "" r.(1) 11;
      let cst = fresh_state st.sk_domain in
      cst.sk_real <- true;
      let addr =
        match st.sk_domain with
        | PF_UNIX -> ADDR_UNIX ""
        | _ -> (
            match parse_peer peer with
            | Some a -> a
            | None -> ADDR_INET (inet_addr_any, 0))
      in
      cst.sk_peer <- Some addr;
      cst.sk_bound <- st.sk_bound;
      remember_sock r.(0) cst;
      (match cloexec with Some b -> apply_cloexec r.(0) b | None -> ());
      (r.(0), addr)

let shutdown fd cmd =
  let how = match cmd with SHUTDOWN_RECEIVE -> 0 | SHUTDOWN_SEND -> 1
                         | SHUTDOWN_ALL -> 2 in
  let st = u_shutdown fd how in
  if st <> 0 then net_fail "shutdown" "" st 107

let getsockname fd =
  match sock_of fd with
  | Some { sk_bound = Some a; _ } -> a
  | Some st ->
      if st.sk_domain = PF_UNIX then ADDR_UNIX ""
      else ADDR_INET (inet_addr_any, 0)
  | None -> fail 88 "getsockname" ""

let getpeername fd =
  match sock_of fd with
  | Some { sk_peer = Some a; _ } -> a
  | Some _ -> fail 107 "getpeername" ""
  | None -> fail 88 "getpeername" ""

(* recv and send on a connected stream. MSG_PEEK is a real recvfrom
   with the flag, probed; out-of-band and dontroute have no exit and
   refuse rather than quietly becoming plain reads. *)
let recv fd buf ofs len flags =
  check_range "recv" (Bytes.length buf) ofs len;
  if List.mem MSG_OOB flags || List.mem MSG_DONTROUTE flags then
    no_exit "recv with MSG_OOB or MSG_DONTROUTE";
  if List.mem MSG_PEEK flags then begin
    if len = 0 then 0
    else begin
      let r = u_peek fd buf ofs len in
      if r < 0 then net_fail "recv" "" (-r - 1000) 11 else r
    end
  end else read fd buf ofs len

let send fd buf ofs len flags =
  if flags <> [] then no_exit "send with message flags";
  single_write fd buf ofs len

let send_substring fd s ofs len flags =
  if flags <> [] then no_exit "send_substring with message flags";
  single_write_substring fd s ofs len

type socket_bool_option =
  | SO_DEBUG | SO_BROADCAST | SO_REUSEADDR | SO_KEEPALIVE | SO_DONTROUTE
  | SO_OOBINLINE | SO_ACCEPTCONN | TCP_NODELAY | IPV6_ONLY | SO_REUSEPORT

type socket_int_option =
  | SO_SNDBUF | SO_RCVBUF | SO_ERROR | SO_TYPE | SO_RCVLOWAT | SO_SNDLOWAT

type socket_optint_option = SO_LINGER
type socket_float_option = SO_RCVTIMEO | SO_SNDTIMEO

(* Linux option numbers, and the generic setsockopt and
   getsockopt_int exits under them are real syscalls, probed. An
   option set before bind or connect is remembered and applied to
   the true socket when it materializes; reading one back before
   that answers what was set, or the kernel's default shape. The
   generic getsockopt exit is broken in the backend -- it passes the
   capacity where the kernel wants a pointer to the length -- so
   float options cannot be read back and this layer answers what it
   set, which is on the bear note. *)
let bool_opt = function
  | SO_DEBUG -> (1, 1) | SO_BROADCAST -> (1, 6) | SO_REUSEADDR -> (1, 2)
  | SO_KEEPALIVE -> (1, 9) | SO_DONTROUTE -> (1, 5) | SO_OOBINLINE -> (1, 10)
  | SO_ACCEPTCONN -> (1, 30) | TCP_NODELAY -> (6, 1) | IPV6_ONLY -> (41, 26)
  | SO_REUSEPORT -> (1, 15)

let int_opt = function
  | SO_SNDBUF -> (1, 7) | SO_RCVBUF -> (1, 8) | SO_ERROR -> (1, 4)
  | SO_TYPE -> (1, 3) | SO_RCVLOWAT -> (1, 18) | SO_SNDLOWAT -> (1, 19)

let set_opt fn fd (level, opt) v =
  match sock_of fd with
  | Some st when not st.sk_real ->
      st.sk_opts <-
        (level, opt, v)
        :: List.filter (fun (l, o, _) -> not (l = level && o = opt)) st.sk_opts
  | _ ->
      let r = u_sockopt_int 1 fd level opt v in
      if r.(0) <> 0 then net_fail fn "" r.(0) 92

let get_opt fn fd (level, opt) =
  match sock_of fd with
  | Some st when not st.sk_real -> (
      match
        List.find_opt (fun (l, o, _) -> l = level && o = opt) st.sk_opts
      with
      | Some (_, _, v) -> v
      | None -> if opt = 3 then 1 else 0)
  | _ ->
      let r = u_sockopt_int 0 fd level opt 0 in
      if r.(0) <> 0 then net_fail fn "" r.(0) 92;
      r.(1)

let setsockopt fd o b = set_opt "setsockopt" fd (bool_opt o) (if b then 1 else 0)
let getsockopt fd o = get_opt "getsockopt" fd (bool_opt o) <> 0
let setsockopt_int fd o v = set_opt "setsockopt_int" fd (int_opt o) v
let getsockopt_int fd o = get_opt "getsockopt_int" fd (int_opt o)

let getsockopt_error fd =
  let e = get_opt "getsockopt_error" fd (1, 4) in
  if e = 0 then None else Some (error_of_errno e)

let float_opt = function SO_RCVTIMEO -> 20 | SO_SNDTIMEO -> 21

let setsockopt_float fd o t =
  let opt = float_opt o in
  match sock_of fd with
  | Some st ->
      st.sk_times <-
        (opt, t) :: List.filter (fun (x, _) -> x <> opt) st.sk_times;
      if st.sk_real then begin
        let sec = int_of_float t in
        let usec = int_of_float ((t -. float_of_int sec) *. 1e6) in
        let s = u_sockopt_time fd opt sec usec in
        if s <> 0 then net_fail "setsockopt_float" "" s 92
      end
  | None ->
      let sec = int_of_float t in
      let usec = int_of_float ((t -. float_of_int sec) *. 1e6) in
      let s = u_sockopt_time fd opt sec usec in
      if s <> 0 then net_fail "setsockopt_float" "" s 92

let getsockopt_float fd o =
  match sock_of fd with
  | Some st -> (
      match List.assoc_opt (float_opt o) st.sk_times with
      | Some t -> t
      | None -> 0.0)
  | None -> 0.0

(* SO_LINGER wants a struct the int exit cannot spell and the
   generic get is broken, so it refuses rather than setting half of
   it. ococ does not use it. *)
let setsockopt_optint _ _ _ = no_exit "setsockopt_optint (SO_LINGER)"
let getsockopt_optint _ _ = no_exit "getsockopt_optint (SO_LINGER)"

let open_connection addr =
  let fd = socket (domain_of_sockaddr addr) SOCK_STREAM 0 in
  (try connect fd addr
   with exn -> ignore (raw_close fd); raise exn);
  (chan_in fd, chan_out fd)

let shutdown_connection ic =
  shutdown (fd_of_chan_in ic) SHUTDOWN_SEND

(* ---------- name resolution ---------- *)

type host_entry = {
  h_name : string; h_aliases : string array; h_addrtype : socket_domain;
  h_addr_list : inet_addr array;
}

type protocol_entry = {
  p_name : string; p_aliases : string array; p_proto : int;
}

type service_entry = {
  s_name : string; s_aliases : string array; s_port : int; s_proto : string;
}

type addr_info = {
  ai_family : socket_domain; ai_socktype : socket_type; ai_protocol : int;
  ai_addr : sockaddr; ai_canonname : string;
}

type getaddrinfo_option =
  | AI_FAMILY of socket_domain | AI_SOCKTYPE of socket_type
  | AI_PROTOCOL of int | AI_NUMERICHOST | AI_CANONNAME | AI_PASSIVE

(* The backend resolver reads /etc/hosts and speaks DNS itself. It
   hands back formatted addresses, which this layer parses rather
   than trusting handle offsets it did not probe. The probe ran
   behind a wildcard resolver that answered even
   nosuch.invalid.example, so the failure shape still wants a
   differential run on an honest network; an empty list is what
   stock promises for an unknown host, and that is what a failed
   resolve becomes here. *)
let resolve host port =
  let a, n = u_resolve host port in
  List.filter_map (fun i -> parse_peer a.(i)) (List.init n (fun i -> i))

let service_port service =
  if service = "" then Some 0
  else
    match int_of_string_opt service with
    | Some p -> Some p
    | None -> (
        match read_whole_opt "/etc/services" with
        | None -> None
        | Some s ->
            List.find_map
              (fun l ->
                let l =
                  match String.index_opt l '#' with
                  | Some i -> String.sub l 0 i
                  | None -> l
                in
                let ws =
                  List.filter (fun w -> w <> "")
                    (String.split_on_char ' '
                       (String.map (fun c -> if c = '\t' then ' ' else c) l))
                in
                match ws with
                | name :: pp :: _
                  when name = service
                       && (match String.split_on_char '/' pp with
                           | [ _; "tcp" ] -> true
                           | _ -> false) ->
                    int_of_string_opt (List.hd (String.split_on_char '/' pp))
                | _ -> None)
              (String.split_on_char '\n' s))

let getaddrinfo host service opts =
  match service_port service with
  | None -> []
  | Some port ->
      let family =
        List.find_map (function AI_FAMILY f -> Some f | _ -> None) opts
      in
      let socktype =
        Option.value ~default:SOCK_STREAM
          (List.find_map (function AI_SOCKTYPE t -> Some t | _ -> None) opts)
      in
      let passive = List.mem AI_PASSIVE opts in
      let addrs =
        if host = "" then
          [ ADDR_INET
              ((if passive then inet_addr_any else inet_addr_loopback), port) ]
        else if List.mem AI_NUMERICHOST opts then
          (try [ ADDR_INET (inet_addr_of_string host, port) ]
           with _ -> [])
        else resolve host port
      in
      List.filter_map
        (fun a ->
          let f = domain_of_sockaddr a in
          if family <> None && family <> Some f then None
          else
            Some { ai_family = f; ai_socktype = socktype;
                   ai_protocol = (if socktype = SOCK_DGRAM then 17 else 6);
                   ai_addr = a;
                   ai_canonname =
                     (if List.mem AI_CANONNAME opts then host else "") })
        addrs

let gethostbyname name =
  match resolve name 0 with
  | [] -> raise Not_found
  | addrs ->
      let inets =
        List.filter_map
          (function ADDR_INET (a, _) -> Some a | ADDR_UNIX _ -> None)
          addrs
      in
      if inets = [] then raise Not_found;
      { h_name = name; h_aliases = [||];
        h_addrtype = (if (List.hd inets).ia_v6 then PF_INET6 else PF_INET);
        h_addr_list = Array.of_list inets }

type name_info = { ni_hostname : string; ni_service : string }

type getnameinfo_option =
  | NI_NOFQDN | NI_NUMERICHOST | NI_NAMEREQD | NI_NUMERICSERV | NI_DGRAM

(* Numeric answers only: there is no reverse resolver exit worth
   trusting yet, and NI_NAMEREQD deserves a refusal rather than a
   number dressed as a name. *)
let getnameinfo addr opts =
  match addr with
  | ADDR_UNIX p -> { ni_hostname = p; ni_service = "" }
  | ADDR_INET (a, port) ->
      if List.mem NI_NAMEREQD opts then
        no_exit "getnameinfo with NI_NAMEREQD (no reverse resolver)";
      { ni_hostname = string_of_inet_addr a; ni_service = string_of_int port }

(* ---------- terminal ---------- *)

type terminal_io = {
  mutable c_ignbrk : bool; mutable c_brkint : bool; mutable c_ignpar : bool;
  mutable c_parmrk : bool; mutable c_inpck : bool; mutable c_istrip : bool;
  mutable c_inlcr : bool; mutable c_igncr : bool; mutable c_icrnl : bool;
  mutable c_ixon : bool; mutable c_ixoff : bool; mutable c_opost : bool;
  mutable c_obaud : int; mutable c_ibaud : int; mutable c_csize : int;
  mutable c_cstopb : int; mutable c_cread : bool; mutable c_parenb : bool;
  mutable c_parodd : bool; mutable c_hupcl : bool; mutable c_clocal : bool;
  mutable c_isig : bool; mutable c_icanon : bool; mutable c_noflsh : bool;
  mutable c_echo : bool; mutable c_echoe : bool; mutable c_echok : bool;
  mutable c_echonl : bool; mutable c_vintr : char; mutable c_vquit : char;
  mutable c_verase : char; mutable c_vkill : char; mutable c_veof : char;
  mutable c_veol : char; mutable c_vmin : int; mutable c_vtime : int;
  mutable c_vstart : char; mutable c_vstop : char;
}

type setattr_when = TCSANOW | TCSADRAIN | TCSAFLUSH
type flush_queue = TCIFLUSH | TCOFLUSH | TCIOFLUSH
type flow_action = TCOOFF | TCOON | TCIOFF | TCION

(* Termios, in two shapes, and the capability decides which one a
   build gets.

   With the ioctl exit this is exact: TCGETS and TCSETS on the
   kernel's own 36-byte struct termios, with TCSETSW and TCSETSF
   for the drain and flush spellings. The mapping below was probed
   field by field against stock on a pty, including the parts that
   are easy to get quietly wrong. Tcsetattr starts from the
   kernel's current struct and changes only the fields the record
   names, so flags OCaml has no name for -- IUTF8, ECHOCTL, IEXTEN,
   the ONLCR family -- survive a call that only clears echo, which
   is what stock does and what a fresh struct would destroy. Baud
   rates are real rates in the record and CBAUD codes in the
   kernel, and an unknown rate is EINVAL before anything reaches
   the kernel. One rate goes down, not two: glibc's cfsetispeed
   makes a nonzero input rate win outright, so setting 115200 out
   and 9600 in reads back 9600 both ways under stock, probed, and
   spelling CIBAUD properly would be more correct than the
   program being imitated. The
   pty driver sanitizes some of this itself -- it forced CS8 and
   made the input rate win in the probe -- and that is the kernel
   talking, identically to stock, because both sides now hand it
   the same bytes.

   What exactness buys is concrete. ococ's auth prompt clears only
   c_echo, and the secret stops echoing. Its notty setup clears
   only CR translation, and return stays distinguishable from
   ctrl+j without raw mode doing it by accident. And notty's own
   four-flag setup stops becoming the whole of cfmakeraw, so ICRNL,
   OPOST and IEXTEN keep stock's readings instead of the three
   differences docs/NOTTY-BEAR.md measured.

   Without the exit, the older shape stays: the backend's raw_enter
   and raw_leave are all there is, so tcgetattr answers a
   conventional cooked record, a record with c_icanon cleared
   enters raw mode, the original leaves it, and anything in
   between is recorded but does not reach the kernel. That
   deviation is written here rather than hidden, because refusing
   tcgetattr outright would leave ococ's TUI uncompilable over call
   sites that want raw mode and restore. *)

let tcgets = 0x5401
let tcsets = 0x5402
let tcsetsw = 0x5403
let tcsetsf = 0x5404
let tcsbrk = 0x5409
let tcxonc = 0x540A
let tcflsh = 0x540B
let tiocswinsz = 0x5414

let baud_table =
  [ (0, 0); (50, 1); (75, 2); (110, 3); (134, 4); (150, 5); (200, 6);
    (300, 7); (600, 8); (1200, 9); (1800, 10); (2400, 11); (4800, 12);
    (9600, 13); (19200, 14); (38400, 15); (57600, 4097); (115200, 4098);
    (230400, 4099); (460800, 4100); (500000, 4101); (576000, 4102);
    (921600, 4103); (1000000, 4104); (1152000, 4105); (1500000, 4106);
    (2000000, 4107); (2500000, 4108); (3000000, 4109); (3500000, 4110);
    (4000000, 4111) ]

let get_u32 b o =
  Char.code (Bytes.get b o)
  lor (Char.code (Bytes.get b (o + 1)) lsl 8)
  lor (Char.code (Bytes.get b (o + 2)) lsl 16)
  lor (Char.code (Bytes.get b (o + 3)) lsl 24)

let set_u32 b o v =
  for i = 0 to 3 do
    Bytes.set b (o + i) (Char.chr ((v lsr (8 * i)) land 255))
  done

let kernel_termios fn fd =
  let b = Bytes.create 64 in
  let r = u_ioctl_buf fd tcgets b in
  if r < 0 then fail (-r) fn "";
  b

let record_of_kernel b =
  let iflag = get_u32 b 0 and oflag = get_u32 b 4 in
  let cflag = get_u32 b 8 and lflag = get_u32 b 12 in
  let cc i = Bytes.get b (17 + i) in
  let rate code =
    match List.find_opt (fun (_, c) -> c = code) baud_table with
    | Some (r, _) -> r
    | None -> 0
  in
  let ocode = cflag land 4111 in
  let icode = (cflag lsr 16) land 4111 in
  { c_ignbrk = iflag land 0o1 <> 0; c_brkint = iflag land 0o2 <> 0;
    c_ignpar = iflag land 0o4 <> 0; c_parmrk = iflag land 0o10 <> 0;
    c_inpck = iflag land 0o20 <> 0; c_istrip = iflag land 0o40 <> 0;
    c_inlcr = iflag land 0o100 <> 0; c_igncr = iflag land 0o200 <> 0;
    c_icrnl = iflag land 0o400 <> 0; c_ixon = iflag land 0o2000 <> 0;
    c_ixoff = iflag land 0o10000 <> 0;
    c_opost = oflag land 0o1 <> 0;
    c_obaud = rate ocode;
    c_ibaud = rate (if icode = 0 then ocode else icode);
    c_csize = 5 + ((cflag land 0o60) lsr 4);
    c_cstopb = (if cflag land 0o100 <> 0 then 2 else 1);
    c_cread = cflag land 0o200 <> 0; c_parenb = cflag land 0o400 <> 0;
    c_parodd = cflag land 0o1000 <> 0; c_hupcl = cflag land 0o2000 <> 0;
    c_clocal = cflag land 0o4000 <> 0;
    c_isig = lflag land 0o1 <> 0; c_icanon = lflag land 0o2 <> 0;
    c_noflsh = lflag land 0o200 <> 0; c_echo = lflag land 0o10 <> 0;
    c_echoe = lflag land 0o20 <> 0; c_echok = lflag land 0o40 <> 0;
    c_echonl = lflag land 0o100 <> 0;
    c_vintr = cc 0; c_vquit = cc 1; c_verase = cc 2; c_vkill = cc 3;
    c_veof = cc 4; c_veol = cc 11;
    c_vmin = Char.code (cc 6); c_vtime = Char.code (cc 5);
    c_vstart = cc 8; c_vstop = cc 9 }

let kernel_of_record b t =
  let code rate =
    match List.assoc_opt rate baud_table with
    | Some c -> c
    | None -> fail 22 "tcsetattr" ""
  in
  if t.c_csize < 5 || t.c_csize > 8 then fail 22 "tcsetattr" "";
  if t.c_cstopb <> 1 && t.c_cstopb <> 2 then fail 22 "tcsetattr" "";
  let ocode = code t.c_obaud and icode = code t.c_ibaud in
  let set_bits word pairs =
    List.fold_left
      (fun w (bit, on) -> if on then w lor bit else w land lnot bit)
      word pairs
  in
  set_u32 b 0
    (set_bits (get_u32 b 0)
       [ (0o1, t.c_ignbrk); (0o2, t.c_brkint); (0o4, t.c_ignpar);
         (0o10, t.c_parmrk); (0o20, t.c_inpck); (0o40, t.c_istrip);
         (0o100, t.c_inlcr); (0o200, t.c_igncr); (0o400, t.c_icrnl);
         (0o2000, t.c_ixon); (0o10000, t.c_ixoff) ]);
  set_u32 b 4 (set_bits (get_u32 b 4) [ (0o1, t.c_opost) ]);
  let cflag =
    set_bits (get_u32 b 8)
      [ (0o100, t.c_cstopb = 2); (0o200, t.c_cread); (0o400, t.c_parenb);
        (0o1000, t.c_parodd); (0o2000, t.c_hupcl); (0o4000, t.c_clocal) ]
  in
  let cflag =
    (cflag land lnot (4111 lor (4111 lsl 16) lor 0o60))
    lor (if icode <> 0 then icode else ocode)
    lor ((t.c_csize - 5) lsl 4)
  in
  set_u32 b 8 cflag;
  set_u32 b 12
    (set_bits (get_u32 b 12)
       [ (0o1, t.c_isig); (0o2, t.c_icanon); (0o200, t.c_noflsh);
         (0o10, t.c_echo); (0o20, t.c_echoe); (0o40, t.c_echok);
         (0o100, t.c_echonl) ]);
  let cc i c = Bytes.set b (17 + i) c in
  cc 0 t.c_vintr; cc 1 t.c_vquit; cc 2 t.c_verase; cc 3 t.c_vkill;
  cc 4 t.c_veof; cc 11 t.c_veol;
  cc 6 (Char.chr (t.c_vmin land 255));
  cc 5 (Char.chr (t.c_vtime land 255));
  cc 8 t.c_vstart; cc 9 t.c_vstop;
  b

let cooked_termios () =
  { c_ignbrk = false; c_brkint = true; c_ignpar = false; c_parmrk = false;
    c_inpck = false; c_istrip = false; c_inlcr = false; c_igncr = false;
    c_icrnl = true; c_ixon = true; c_ixoff = false; c_opost = true;
    c_obaud = 38400; c_ibaud = 38400; c_csize = 8; c_cstopb = 1;
    c_cread = true; c_parenb = false; c_parodd = false; c_hupcl = true;
    c_clocal = false; c_isig = true; c_icanon = true; c_noflsh = false;
    c_echo = true; c_echoe = true; c_echok = true; c_echonl = false;
    c_vintr = '\003'; c_vquit = '\028'; c_verase = '\127'; c_vkill = '\021';
    c_veof = '\004'; c_veol = '\000'; c_vmin = 1; c_vtime = 0;
    c_vstart = '\017'; c_vstop = '\019' }

let term_sessions : (int * int * terminal_io) list ref = ref []

let tcgetattr fd =
  if have_ioctl () then record_of_kernel (kernel_termios "tcgetattr" fd)
  else begin
    if u_isatty fd = 0 then fail 25 "tcgetattr" "";
    match List.find_opt (fun (f, _, _) -> f = fd) !term_sessions with
    | Some (_, _, t) -> { t with c_vmin = t.c_vmin }
    | None -> cooked_termios ()
  end

let tcsetattr fd when_ t =
  if have_ioctl () then begin
    let b = kernel_of_record (kernel_termios "tcsetattr" fd) t in
    let req =
      match when_ with
      | TCSANOW -> tcsets | TCSADRAIN -> tcsetsw | TCSAFLUSH -> tcsetsf
    in
    let r = u_ioctl_buf fd req b in
    if r < 0 then fail (-r) "tcsetattr" ""
  end else begin
    if u_isatty fd = 0 then fail 25 "tcsetattr" "";
    let existing = List.find_opt (fun (f, _, _) -> f = fd) !term_sessions in
    if not t.c_icanon then begin
      match existing with
      | Some (f, s, _) when s <> 0 ->
          term_sessions :=
            (f, s, t) :: List.filter (fun (x, _, _) -> x <> fd) !term_sessions
      | _ ->
          let r = u_raw_enter fd in
          if r.(1) <> 0 then fail 25 "tcsetattr" "";
          term_sessions :=
            (fd, r.(0), t)
            :: List.filter (fun (x, _, _) -> x <> fd) !term_sessions
    end else begin
      (match existing with
       | Some (_, s, _) when s <> 0 -> ignore (u_raw_leave s)
       | _ -> ());
      term_sessions :=
        (fd, 0, t) :: List.filter (fun (x, _, _) -> x <> fd) !term_sessions
    end
  end

(* The rest of the terminal family rides the same ioctl. Drain is
   TCSBRK with a nonzero word, which is glibc's own spelling, and
   without the exit it keeps the old reading: a tty check and
   nothing else, since output through our channels is already in
   the kernel's hands by the time a program asks. Flush, flow and
   break have no honest approximation, so they refuse by name until
   the exit lands. *)
let tcdrain fd =
  if have_ioctl () then begin
    let r = u_ioctl_arg fd tcsbrk 1 in
    if r < 0 then fail (-r) "tcdrain" ""
  end else if u_isatty fd = 0 then fail 25 "tcdrain" ""

let tcflush fd q =
  if not (have_ioctl ()) then no_signal_exit "tcflush (sa_ioctl)";
  let a = match q with TCIFLUSH -> 0 | TCOFLUSH -> 1 | TCIOFLUSH -> 2 in
  let r = u_ioctl_arg fd tcflsh a in
  if r < 0 then fail (-r) "tcflush" ""

let tcflow fd a =
  if not (have_ioctl ()) then no_signal_exit "tcflow (sa_ioctl)";
  let v = match a with TCOOFF -> 0 | TCOON -> 1 | TCIOFF -> 2 | TCION -> 3 in
  let r = u_ioctl_arg fd tcxonc v in
  if r < 0 then fail (-r) "tcflow" ""

let tcsendbreak fd duration =
  if not (have_ioctl ()) then no_signal_exit "tcsendbreak (sa_ioctl)";
  (* Bear's whitelist carries TCSBRK and not TCSBRKP, so a nonzero
     duration still sends a break and the kernel picks its length
     (0.25-0.5s). The note asks for TCSBRKP; until then the length
     is the one thing this call can't honour, and refusing a break
     over its duration would be worse. *)
  let _ = duration in
  let r = u_ioctl_arg fd tcsbrk 0 in
  if r < 0 then fail (-r) "tcsendbreak" ""

(* ---------- ococ's pty stubs ----------

   lib/pty_stubs.c in its exact shape: spawn takes argv, env, cwd,
   cols and rows and answers (pid, master_fd), resize takes the
   descriptor. The backend's sa_pty_spawn_cwd (bear 3ead3ad) is
   already a real forkpty -- controlling terminal, own session,
   the winsize it was asked for, and the child chdirs to the
   requested cwd before exec, all probed -- so what this layer
   adds is everything the C
   stub did around it, plus the one thing only bear can give us:
   the master descriptor itself, which sits at +8 in his handle
   entry while the handle we get is a registry number that
   sa_fd_read answers EBADF for. Without sa_pty_master_fd the spawn
   refuses by name, because faking a descriptor out of a handle is
   the kind of lie that would let ococ's engine start and then
   write its terminal input to stdout, which is literally what the
   first handle does today.

   The stub's failure shape matters as much as its success. A
   program that cannot be found, or a cwd that cannot be entered,
   is a child that exits 127 with a live master, not an exception:
   ococ surfaces it as an immediately-exited terminal, and a
   Unix_error here would take a different path through its engine.
   So the prechecks that make create_process honest turn into a
   127 child here instead. The environment and the close-on-exec
   closings ride the same wrapper spawn uses. The cwd goes to the
   backend as-is -- empty means inherit, which is length 0 on the
   wire, and a cwd the child cannot enter is the backend's own
   127 -- so the parent never chdirs around the call the way it
   used to, and no other thread can observe a moved process. The
   master joins the close-on-exec registry before it goes back,
   because the C stub sets FD_CLOEXEC before returning and a
   concurrent spawn must not inherit the terminal. *)

let pty_spawn_stub argv env cwd cols rows =
  if not (have_pty_fd ()) then
    raise
      (Failure
         "pty spawn: the ocaml-sci backend does not export the pty \
          master descriptor yet (sa_pty_master_fd, \
          docs/SIGNALS-BEAR.md); the handle layer works, but a \
          handle is not a Unix.file_descr and the frontend will not \
          fake one");
  if Array.length argv = 0 then invalid_arg "pty_spawn: empty argv";
  let exit127 = [| "/bin/sh"; "-c"; "exit 127" |] in
  (* A cwd past the backend's staging cap would come back as a
     spawn status, not the 127 child the stub promises, so it
     takes the same exit127 path a missing program does. *)
  let wrapped, cwd =
    if String.length cwd > 7936 then (exit127, "")
    else
      match
        (try Some (find_prog "pty_spawn" argv.(0) env true)
         with Unix_error _ -> None)
      with
      | None -> (exit127, "")
      | Some real ->
          let argv, _arg0 =
            wrap_argv "pty_spawn" real argv env true (cloexec_closings ())
          in
          (argv, cwd)
  in
  let r = pty_spawn_h wrapped.(0) wrapped cols rows cwd in
  if r.(0) <> 0 || r.(1) < 0 then fail 5 "pty_spawn" "";
  let handle, pid = (r.(1), r.(2)) in
  let borrowed = pty_master_fd handle in
  if borrowed < 0 then
    raise
      (Failure
         ("pty spawn: sa_pty_master_fd refused a handle \
           sa_pty_spawn_cwd just returned, errno "
          ^ string_of_int (-borrowed)
          ^ "; that is a backend inconsistency, not a program error"));
  (* The descriptor is borrowed, owned by the session, so the
     program gets a dup it can close, set nonblocking and select
     on without the registry entry going stale under it. Close
     takes both halves; see there. *)
  let master = u_dup borrowed in
  if master < 0 then fail (-master) "pty_spawn" "";
  cloexec_set master true;
  pty_children := (pid, handle) :: !pty_children;
  pty_masters := (master, handle) :: !pty_masters;
  (pid, master)

(* Resize by descriptor. With ioctl this is TIOCSWINSZ on the
   descriptor itself, exactly the C stub, and it works on any
   terminal rather than only ours; the kernel then sends SIGWINCH
   to the foreground group, which is how the child learns. Without
   ioctl the fd-to-handle map carries our own masters, and a
   descriptor we did not spawn gets EBADF rather than a shrug. *)
let pty_resize_stub fd cols rows =
  if have_ioctl () then begin
    let b = Bytes.create 8 in
    let u16 o v =
      Bytes.set b o (Char.chr (v land 255));
      Bytes.set b (o + 1) (Char.chr ((v lsr 8) land 255))
    in
    u16 0 rows;
    u16 2 cols;
    let r = u_ioctl_buf fd tiocswinsz b in
    if r < 0 then fail (-r) "pty_resize" ""
  end else
    match List.assoc_opt fd !pty_masters with
    | Some h ->
        let r = pty_op 1 h cols rows in
        if r.(0) <> 0 then fail 9 "pty_resize" ""
    | None -> fail 9 "pty_resize" ""

(* ococ 0.1.48's terminal-restore stubs. Install hands the backend
   the caller's restore sequence; it keeps a 255-byte-truncated
   copy, stdin's pre-TUI termios and the owner pid, and covers the
   eight fatal signals. Set_active only flips the flag: release
   clears it before writing the sequence itself, so the handler
   never double-restores, and a forked child never restores the
   parent's terminal. Both answer unit whatever happened, like
   the C; the one refusal is a backend without the exits, raised
   by name so a missing capability is never faked as installed. *)
let term_restore_install_stub seq =
  if have_term_restore () then ignore (u_term_restore_install seq)
  else no_signal_exit "term_restore_install (sa_term_restore_install)"

let term_restore_set_active_stub active =
  if have_term_restore () then
    ignore (u_term_restore_set_active (if active then 1 else 0))
  else
    no_signal_exit "term_restore_set_active (sa_term_restore_set_active)"

(* sqrequest's brotli/zstd decoder (sqrequest/sq_stubs.c,
   sq_decode_dl). The C stub dlopens libbrotlidec.so.1 or
   libzstd.so.1 only when a server actually sends that encoding,
   pulls compressed bytes through the caller's read callback and
   pushes decompressed chunks through its write callback, and
   fails the one request loudly when the library is absent. A
   statically linked SA binary has no dlopen to offer, and the
   backend exports no brotli or zstd exit yet (the gap belongs to
   bear, with the tree-sitter and QUIC dynamic loaders as the
   precedent), so this layer keeps the stub's contract with the
   system's decoder programs instead: the same "system provides
   the codec, loaded on first use, loud when missing" shape, one
   process boundary further out. gzip and deflate never come here;
   sqrequest inflates those itself in OCaml.

   Discovery mirrors the C's library names in program terms.
   zstd is zstd or unzstd; brotli is the brotli CLI, and because
   Ubuntu ships libbrotlidec1 everywhere but the brotli package
   hardly anywhere, a python3 with the brotli module (the same
   system library through its binding, Decompressor.process is
   genuinely streaming) stands behind it. No decoder at all is a
   Failure naming what was looked for, never identity bytes
   passed off as decoded -- a caller that advertised br must not
   be handed compressed bytes wearing a decoded label.

   The pump is the part that can deadlock, so it never blocks on
   the decoder in one direction while the other could be full.
   Both pipes are nonblocking and select decides; the only
   blocking call is the caller's own read, made when nothing is
   pending to feed, and a decoder that fills its output pipe
   during that read simply waits until the next select drains it.
   The caller's exceptions (a cancelled request, a dead socket)
   kill the decoder and go back up unchanged, which is what the
   C does with its stored exception. A decoder that exits nonzero
   -- corrupt input, truncated stream -- becomes a Failure after
   the output drains, so the caller sees every byte that decoded
   cleanly before it sees the error. *)
let sq_decode_dl_stub kind read_fn write_fn =
  let candidates =
    match kind with
    | "zstd" ->
        [ ("zstd", [| "zstd"; "-d"; "-c"; "-q" |]);
          ("unzstd", [| "unzstd"; "-c"; "-q" |]) ]
    | "br" ->
        [ ("brotli", [| "brotli"; "-d"; "-c" |]);
          ( "python3",
            [| "python3"; "-c";
               "import brotli,sys\n\
                d=brotli.Decompressor()\n\
                r=sys.stdin.buffer; w=sys.stdout.buffer\n\
                while True:\n\
                \ c=r.read(65536)\n\
                \ if not c: break\n\
                \ o=d.process(c)\n\
                \ if o: w.write(o); w.flush()\n\
                if not d.is_finished(): sys.exit(1)\n" |] ) ]
    | _ -> failwith "sqrequest: unknown dl decoder kind"
  in
  let env = environment () in
  let rec pick = function
    | [] -> None
    | (prog, args) :: rest -> (
        match
          (try Some (find_prog "sq_decode_dl" prog env true)
           with Unix_error _ -> None)
        with
        | Some real -> Some (real, args)
        | None -> pick rest)
  in
  let prog, args =
    match pick candidates with
    | Some p -> p
    | None ->
        failwith
          ("sqrequest: no system " ^ kind
           ^ " decoder found (looked for "
           ^ String.concat ", " (List.map fst candidates)
           ^ " on PATH); the C stub dlopens the system library \
              and the SA backend has no brotli/zstd exit yet, so \
              this request cannot be decoded here")
  in
  let ir, iw = pipe ~cloexec:true () in
  let or_, ow = pipe ~cloexec:true () in
  let pid =
    try spawn "create_process" prog args None 0 (ir, ow, 2)
    with exn ->
      List.iter
        (fun d -> ignore (raw_close d); cloexec_set d false)
        [ ir; iw; or_; ow ];
      raise exn
  in
  List.iter (fun d -> ignore (raw_close d); cloexec_set d false) [ ir; ow ];
  set_nonblock iw;
  set_nonblock or_;
  let in_buf = Bytes.create 65536 in
  let out_buf = Bytes.create 65536 in
  let pending = ref 0 (* bytes in in_buf *) in
  let sent = ref 0 in
  let input_done = ref false in
  let output_done = ref false in
  let cleanup () =
    List.iter
      (fun d -> ignore (raw_close d); cloexec_set d false)
      [ iw; or_ ]
  in
  let reap () =
    try snd (waitpid [] pid) with Unix_error _ -> WEXITED 0
  in
  (try
     while not !output_done do
       if !pending = !sent && not !input_done then begin
         let n = read_fn in_buf in
         if n <= 0 then begin
           input_done := true;
           ignore (raw_close iw);
           cloexec_set iw false
         end
         else begin
           pending := min n (Bytes.length in_buf);
           sent := 0
         end
       end;
       let writes =
         if (not !input_done) && !sent < !pending then [ iw ] else []
       in
       let readable, writable, _ =
         try select [ or_ ] writes [] (-1.0)
         with Unix_error (EINTR, _, _) -> ([], [], [])
       in
       if readable <> [] then begin
         match
           (try `N (read or_ out_buf 0 (Bytes.length out_buf))
            with
            | Unix_error (EAGAIN, _, _) | Unix_error (EINTR, _, _) -> `Again)
         with
         | `Again -> ()
         | `N 0 -> output_done := true
         | `N n -> write_fn (Bytes.sub_string out_buf 0 n)
       end;
       if writable <> [] && not !input_done then
         match
           (try `N (single_write iw in_buf !sent (!pending - !sent))
            with
            | Unix_error (EAGAIN, _, _) | Unix_error (EINTR, _, _) -> `Again
            | Unix_error (EPIPE, _, _) -> `Gone)
         with
         | `Again -> ()
         | `Gone ->
             (* The decoder died mid-stream. Stop feeding it and let
                the drain finish; its exit status carries the error. *)
             input_done := true;
             pending := !sent;
             ignore (raw_close iw);
             cloexec_set iw false
         | `N n -> sent := !sent + n
     done
   with exn ->
     (try kill pid 9 with Unix_error _ -> ());
     ignore (reap ());
     cleanup ();
     raise exn);
  let status = reap () in
  cleanup ();
  match status with
  | WEXITED 0 -> ()
  | WEXITED n ->
      failwith
        (Printf.sprintf
           "sqrequest: %s decoder (%s) exited %d; the response body \
            did not decode cleanly"
           kind prog n)
  | WSIGNALED n ->
      failwith
        (Printf.sprintf "sqrequest: %s decoder (%s) killed by signal %d"
           kind prog n)
  | WSTOPPED _ -> ()
