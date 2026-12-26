# Known limitations

- The source setup targets Windows 11 x64 and CPython 3.11. Other platforms, GPU vendors and driver combinations are not qualified.
- Rendered preview proxies take time to generate. Long UHD workloads and all shutdown conditions have not been exhaustively tested.
- Cuts, music sections, face visibility and shot rankings are estimates. Automatic reframing and interpolation can fail at difficult cuts.
- Generated detail can be inaccurate. Face processing can change appearance. It is disabled by default and has unresolved optional dependency concerns.
- Neural processing requires local models and compatible libraries. NVENC alone does not enable neural inference. The RIFE adapter uses full-frame tensors. High resolutions can exceed available memory.
- Projects reference local media and have a 64 MiB JSON limit. Avoid untrusted inputs and keep backups.
- No model weights, compiled installer or third-party runtimes are included.
