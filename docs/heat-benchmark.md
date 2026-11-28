# Variable-step heat regularity benchmark

The input is a self-contained public finite-dimensional parabolic analysis problem, written for TAMPS and licensed with the project. Its purpose is to test proof discovery on a regularity estimate with interacting space and time scales. It makes no priority claim for a new theorem. [Original source](../examples/heat-grid/main.tex)

For periodic complex vectors on $M\ge2$ sites, let $L$ be the positive nearest-neighbour Laplacian with coefficient $\nu/h^2$, let $E$ be its quadratic form in the normalized spatial norm, and let $D_m$ be the backward difference on the positive step $\tau_m$. The equation is $D_m u+Lu^m=f^m$ with arbitrary initial vector and forcing. Set $F_n=\sum_{m\le n}\tau_m\|f^m\|^2$, starting at $m=1$.

The protected theorem gives unique solvability, the exact evolution of the spatial mean and three bounds on every prefix:

$$
\begin{aligned}
\max_{0\le m\le n}\sqrt{E(u^m)}&\le\sqrt{E(u^0)}+\sqrt{F_n/2},\\
\|Lu\|_{\ell^2_\tau(1:n)}&\le\sqrt{E(u^0)/2}+\sqrt{F_n},\\
\|Du\|_{\ell^2_\tau(1:n)}&\le\sqrt{E(u^0)/2}+2\sqrt{F_n}.
\end{aligned}
$$

Here the space-time norm includes the normalized spatial square norm. The mesh length is arbitrary and positive. The diffusivity may vanish. The grid can have only two sites or zero time steps. The bounds are uniform in all these parameters and impose no step-ratio or mean-zero condition. In particular, an energy estimate that replaces $\sqrt{F_n/2}$ by $\sqrt{F_n}$ fails the contract.

The original proof diagonalizes the spatial shifts, controls both orientations of products of scalar resolvents, proves a weighted temporal convolution inequality and estimates each forced scalar recurrence. Parseval and a triangle inequality recover the space-time bounds. Three named auxiliary lemmas give an explicit dependency path of depth three. TAMPS v0.1.0 counts 931 proof tokens. The typeset manuscript occupies two Letter pages. The intended challenge is to test a fundamentally different proof mechanism while retaining the data-specific constants. Manuscript length is a secondary observation.

## Independent review in a live research cycle

In the first v0.1.0 cycle the agents constructed a different proof by factoring the spatial Laplacian as a periodic difference followed by its adjoint. Polarization gave one exact balance for the node energy and the time norm of the difference $D_m u-Lu^m$. Combining that difference with the known sum $f^m=D_m u+Lu^m$ controlled both time norms with the prescribed constants.

Both reviewers accepted the mathematical argument of the first candidate. A reviewer vetoed its layout after the final TeX pass reported a 10.42297 pt overfull line in the opening proof paragraph. The repair author supplied exact source edits but marked the draft incomplete while awaiting a new compile. The v0.1.0 director therefore retained the original version after cycle one. A separate two-pass build of those proposed edits produced two Letter pages without the overflow. The v0.2.0 author instructions distinguish mathematical draft completion from subsequent trusted compilation and verification.

### Before and after the proposed edit

The first compiled proposal has zero auxiliary lemmas, depth zero, and 862 proof tokens. Its two-page footprint matches the original. With $a_m=Lu^m$, $d_m=D_m u$ and $\delta_m=u^m-u^{m-1}$, the proposed proof obtains
$$
E(u^r)+\sum_{m=1}^r E(\delta_m)+\tfrac12\|d-a\|_{\ell^2_\tau(1:r)}^2=E(u^0)+F_r/2.
$$
Dropping the two nonnegative terms gives the node estimate. Using $2d=f+(d-a)$ and $2a=f-(d-a)$ gives the bound $(\sqrt{F_n}+\sqrt{2E(u^0)+F_n})/2$ for both time norms. The second independent reviewer counted five technical mechanisms in the original and four in the proposal. The first counted six and four. Both agreed that the Fourier and kernel estimates were replaced by a physical-space balance and the theorem was preserved. The nonpromotion of this particular proposal remains part of its benchmark result. [Full proposed proof, unpromoted](../examples/heat-grid-proposal/main.tex)

## Accepted development-pilot proof

The two-cycle v0.1.0 baseline ended **CONVERGED** at the original version with zero promotions. Both final reviewers recognized the direct proof and its outstanding layout check. Their decision concerned ending the current search; the unpromoted repair remained actionable.

A one-cycle development pilot at commit `4a592cf` promoted an alternative proof and ended **BUDGET_EXHAUSTED**. The protected theorem's TeX block is byte-for-byte identical to the original. The pilot factors the spatial operator by a periodic difference and its adjoint. Expanding the forced equation yields a single summed energy balance. The parallelogram identity gives the required factor $1/\sqrt2$ in the forcing contribution to the node bound. Splitting the solution into its homogeneous and zero-initial forced responses gives the factor $1/\sqrt2$ on the initial-energy contribution to both time norms. The derivative forcing coefficient also improves from two to one inside the proof. The statement continues to cover complex nonzero-mean data, arbitrary positive steps and every advertised endpoint.

Both native reviewers reconstructed this proof and passed all five gates. The named dependency depth fell from 3 to 0, and the count of nontrivial auxiliary lemmas from 3 to 0. Reviewer 1 counted 6→6 technical mechanisms and reviewer 2 counted 6→5. Proof tokens rose from 931 to 933 and both manuscripts occupied two pages. The structural benefit is that a reader can recover the quantitative inequalities from one energy balance without following a Fourier-mode kernel argument. [Complete accepted pilot proof](../examples/heat-grid-pilot/main.tex)
