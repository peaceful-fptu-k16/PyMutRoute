"""Build thesis/de_an_thac_si.tex and thesis/masters_thesis_en.tex for Tectonic XeTeX."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THESIS_DIR = ROOT / "thesis"

CHAPTER_FILES_VI: tuple[str, ...] = (
    "ch1_tong_quan.md",
    "ch2_thiet_ke.md",
    "ch3_phuong_phap.md",
    "ch4_cai_dat.md",
    "ch5_thuc_nghiem.md",
    "ch6_ket_luan.md",
)

CHAPTER_FILES_EN: tuple[str, ...] = (
    "en/ch1_introduction.md",
    "en/ch2_design.md",
    "en/ch3_methodology.md",
    "en/ch4_implementation.md",
    "en/ch5_evaluation.md",
    "en/ch6_conclusion.md",
)


_COVER_FRONT_VI = r"""
\begin{titlepage}
\begin{tikzpicture}[remember picture, overlay]
  \draw[line width=1.6pt, color=navyaccent]
    ([xshift=1.8cm,yshift=-1.8cm]current page.north west)
    rectangle
    ([xshift=-1.5cm,yshift=1.8cm]current page.south east);
  \draw[line width=0.5pt, color=navyaccent]
    ([xshift=1.95cm,yshift=-1.95cm]current page.north west)
    rectangle
    ([xshift=-1.65cm,yshift=1.95cm]current page.south east);
\end{tikzpicture}
\centering
\vspace*{0.4cm}
{\large \textbf{TRƯỜNG ĐẠI HỌC FPT}}\\[0.15cm]
{\normalsize \textbf{VIỆN QUẢN TRỊ \& CÔNG NGHỆ FSB
(FPT SCHOOL OF BUSINESS AND TECHNOLOGY)}}\\[1.4cm]

{\large \textbf{ĐỀ ÁN TỐT NGHIỆP THẠC SĨ KỸ THUẬT PHẦN MỀM}}\\[1.3cm]

\rule{0.75\textwidth}{0.6pt}\\[0.5cm]
{\Large \textbf{NGHIÊN CỨU VÀ PHÁT TRIỂN HỆ THỐNG SINH KIỂM THỬ ĐƠN VỊ
TỰ ĐỘNG TỐI ƯU CHI PHÍ CHO DỰ ÁN PYTHON KẾT HỢP ĐỊNH TUYẾN
MÔ HÌNH NGÔN NGỮ VÀ KIỂM THỬ ĐỘT BIẾN}}\\[0.45cm]
{\normalsize \textit{PyMutRoute: Cost-Aware Multi-File Python Unit Test
Generation via Call-Graph Slicing, Equivalent Mutant Filtering,
and Cascaded SLM--LLM Routing}}\\[0.35cm]
\rule{0.75\textwidth}{0.6pt}\\[1.8cm]

\begin{tabular}{@{}p{4.6cm}p{8.8cm}@{}}
\textbf{Học viên thực hiện:} & \textbf{Nguyễn Thanh Bình} \\
\textbf{Email:} & \texttt{binh25ms13259@fsb.edu.vn} \\
\textbf{Đơn vị đào tạo:} & FPT School of Business and Technology,
FPT University, Vietnam \\
\textbf{Sản phẩm phần mềm:} & \texttt{pymutroute v0.2.0}
(CLI, GitHub Action, Dashboard) \\
\end{tabular}

\vfill
{\large Hà Nội / Việt Nam --- Năm 2026}
\vspace*{0.4cm}
\end{titlepage}

\pagenumbering{roman}

\chapter*{Lời cam đoan}
\addcontentsline{toc}{chapter}{Lời cam đoan}
Tôi xin cam đoan toàn bộ nội dung đề án \textit{``Nghiên cứu và phát triển hệ
thống sinh kiểm thử đơn vị tự động tối ưu chi phí cho dự án Python kết hợp định
tuyến mô hình ngôn ngữ và kiểm thử đột biến''} là công trình nghiên cứu độc lập
của cá nhân tôi dưới sự hướng dẫn học thuật tại FPT School of Business and
Technology, FPT University, Vietnam. Mọi số liệu thực nghiệm, nhật ký chạy mô
hình và mã nguồn đối chứng được thu thập trung thực, bảo toàn nguyên trạng các
trường hợp ngoại lệ, và có khả năng tái lập đầy đủ qua gói mã nguồn mở kèm mã
kiểm chứng SHA-256.

\begin{flushright}
\textit{Tác giả đề án}\\
\textbf{Nguyễn Thanh Bình}
\end{flushright}

\chapter*{Lời cảm ơn}
\addcontentsline{toc}{chapter}{Lời cảm ơn}
Tác giả xin gửi lời cảm ơn chân thành tới quý Thầy, Cô giảng viên và cố vấn học
thuật tại \textbf{FPT School of Business and Technology, FPT University,
Vietnam} đã tận tình hướng dẫn, đóng góp nhiều ý kiến chuyên môn quý báu và tạo
điều kiện thuận lợi trong suốt quá trình nghiên cứu, thiết kế và hoàn thiện đề
án Thạc sĩ này.

Tác giả cũng xin cảm ơn cộng đồng mã nguồn mở đứng sau các bộ chuẩn đánh giá và
công cụ nền tảng như MultiFileTest, BugsInPy, Pynguin, CoverUp, \texttt{mutmut}
và họ mô hình \texttt{Qwen2.5-Coder}, những đóng góp này đã giúp toàn bộ chuỗi
thực nghiệm đối chứng đa seed và gói tái lập mở của đề án được kiểm chứng minh
bạch và tái lập hoàn chỉnh.

\begin{flushright}
\textit{Học viên thực hiện}\\
\textbf{Nguyễn Thanh Bình}
\end{flushright}

\chapter*{Tóm tắt đề án}
\addcontentsline{toc}{chapter}{Tóm tắt đề án}
Đề án thiết kế, hiện thực hóa và đánh giá thực nghiệm hệ thống
\textbf{PyMutRoute} (\texttt{v0.2.0}), một khung sinh ca kiểm thử đơn vị tự động
tối ưu chi phí API cho các dự án Python đa tệp thông qua ba đóng góp kỹ thuật
hiệp đồng: (C1) cắt lát ngữ cảnh liên tệp theo đồ thị lời gọi có ngân sách
token; (C2) bộ lọc đột biến tương đương hai tầng (luật AST tĩnh, TCE, Hard
Non-Equivalent Veto Guards + bộ phân loại SLM \emph{counterexample-first}); và
(C3) bộ định tuyến phân tầng SLM$\rightarrow$LLM dẫn hướng thực thi kèm bộ
bảo vệ ngân sách USD và tùy chọn Tri-Zone XGBoost. Ở bản v1.0 (300 lượt
MultiFileTest + 26 lỗi BugsInPy), PyMutRoute đạt \textbf{71,06\%}
MS\textsubscript{all} (\textbf{73,68\%} trên 7 họ), giảm \textbf{25,02\%} chi
phí API so với Pure-LLM ($p < 0,001$) và phát hiện \textbf{57,7\%} lỗi thực tế
(gấp 7,5 lần CoverUp). Ở bản nâng cấp \textbf{v2.0} (150 lượt sạch trên Colab
L4: 120 lượt chính + 30 lượt ablation Gói~2), song song hóa có giới hạn
($W=6$), batch killing ($B=3$), dừng sớm thích ứng và gia cố C2 v2 giúp rút
ngắn \textbf{90,34\%} thời gian thực thi (\textbf{10,35$\times$}: $63,22
\rightarrow \mathbf{6,11}$ phút/repo, $p_{\text{adj}} = 7,64 \times 10^{-6}$),
tiết kiệm \textbf{24,89\%} chi phí so với \texttt{v2\_pure\_llm}
($p_{\text{adj}} = 9,54 \times 10^{-5}$), dẫn đầu hiệu suất chi phí
(\textbf{16,36 MS/1\textcent} tại \textbf{71,60\%} MS\textsubscript{all},
\textbf{83,63\%} MS\textsubscript{cov}), nâng Precision phản chứng C2 từ
\textbf{33,33\%} lên \textbf{58,33\%} (\textbf{63,64\%} đủ AST \texttt{raise},
0 FN mới) và đạt \textbf{0/549} FP Tầng~2 thực tế trên 27.546 đột biến.

\tableofcontents
\begingroup\sloppy
\listoftables
\listoffigures
\endgroup
\clearpage
\pagenumbering{arabic}
"""

_COVER_FRONT_EN = r"""
\begin{titlepage}
\begin{tikzpicture}[remember picture, overlay]
  \draw[line width=1.6pt, color=navyaccent]
    ([xshift=1.8cm,yshift=-1.8cm]current page.north west)
    rectangle
    ([xshift=-1.5cm,yshift=1.8cm]current page.south east);
  \draw[line width=0.5pt, color=navyaccent]
    ([xshift=1.95cm,yshift=-1.95cm]current page.north west)
    rectangle
    ([xshift=-1.65cm,yshift=1.95cm]current page.south east);
\end{tikzpicture}
\centering
\vspace*{0.5cm}
{\large \textbf{FPT UNIVERSITY}}\\[0.15cm]
{\normalsize \textbf{FPT SCHOOL OF BUSINESS AND TECHNOLOGY (FSB)}}\\[1.5cm]

{\large \textbf{MASTER OF SOFTWARE ENGINEERING THESIS}}\\[1.3cm]

\rule{0.80\textwidth}{0.6pt}\\[0.5cm]
{\Large \textbf{PYMUTROUTE: COST-AWARE MULTI-FILE PYTHON UNIT TEST
GENERATION VIA CALL-GRAPH SLICING, EQUIVALENT MUTANT FILTERING,
AND CASCADED SLM--LLM ROUTING}}\\[0.45cm]
\rule{0.80\textwidth}{0.6pt}\\[2.0cm]

\begin{tabular}{@{}p{4.6cm}p{8.8cm}@{}}
\textbf{Author:} & \textbf{Nguyen Thanh Binh} \\
\textbf{Email:} & \texttt{binh25ms13259@fsb.edu.vn} \\
\textbf{Affiliation:} & FPT School of Business and Technology,
FPT University, Vietnam \\
\textbf{Software Artifact:} & \texttt{pymutroute v0.2.0}
(CLI, GitHub Action, Dashboard) \\
\end{tabular}

\vfill
{\large Hanoi, Vietnam --- 2026}
\vspace*{0.4cm}
\end{titlepage}

\pagenumbering{roman}

\chapter*{Declaration of Authorship}
\addcontentsline{toc}{chapter}{Declaration of Authorship}
I hereby declare that this Master's thesis, titled \textit{``PyMutRoute:
Cost-Aware Multi-File Python Unit Test Generation via Call-Graph Slicing,
Equivalent Mutant Filtering, and Cascaded SLM--LLM Routing''}, represents my
independent research and engineering work carried out at FPT School of Business
and Technology, FPT University, Vietnam. All empirical logs, baseline
evaluations, mutant annotations, and zero-score infrastructure edge cases are
reported faithfully without selective exclusion, and every quantitative result
can be independently verified through our SHA-256 replication package.

\begin{flushright}
\textit{Author}\\
\textbf{Nguyen Thanh Binh}
\end{flushright}

\chapter*{Acknowledgments}
\addcontentsline{toc}{chapter}{Acknowledgments}
The author would like to thank the faculty and academic advisors at
\textbf{FPT School of Business and Technology, FPT University, Vietnam}, for
their constructive feedback, guidance, and support throughout this research.
The author also gratefully acknowledges the open-source communities behind
MultiFileTest, BugsInPy, Pynguin, CoverUp, \texttt{mutmut}, and
\texttt{Qwen2.5-Coder} for providing the benchmarks, baseline tools, and
foundation models that made this large-scale empirical study possible.

\begin{flushright}
\textit{Master Candidate}\\
\textbf{Nguyen Thanh Binh}
\end{flushright}

\chapter*{Abstract}
\addcontentsline{toc}{chapter}{Abstract}
Automated unit test generation powered by Large Language Models (LLMs) has
substantially improved structural code coverage, yet applying it to real-world
multi-file Python repositories faces severe import errors, unkillable equivalent
mutants, and prohibitive API costs. This thesis presents \textbf{PyMutRoute}
(\texttt{v0.2.0}), an open-source framework uniting three synergistic
contributions: (C1) token-budgeted cross-file AST and call-graph context
slicing that resolves relative imports and \texttt{\_\_init\_\_.py} re-exports
while scoring cross-file dependency complexity; (C2) a precision-first,
Python-specific two-stage equivalent mutant filter pairing five type-preserving
static AST rules with a conservative local Small Language Model (SLM)
classifier; and (C3) a training-free, execution-guided cascaded
SLM$\rightarrow$LLM router bounded by a hard USD guard. Across 300 multi-seed
MultiFileTest runs ($20$ repositories controlled by $7$ independent families) and
26 verified BugsInPy faults, PyMutRoute achieves the highest overall mutation
score (\textbf{71.06\%} MS\textsubscript{all}; \textbf{73.68\%} across 7
families), cuts Tier~2 API spending by \textbf{25.02\%} versus Pure-LLM
($p < 0.001$, Pareto-optimal) by offloading \textbf{66.12\%} of model calls to
a free local 7B SLM, detects \textbf{57.7\%} of real-world BugsInPy bugs
($7.5\times$ CoverUp), and validates live component ablations, a learned XGBoost
pre-router (\textbf{-20.6\%} live wall-clock runtime), and zero-regression
test-smell refactoring at \$0.0000 API cost. The upgraded \textbf{v2.0}
engine (150 clean Colab L4 runs: 120 main-benchmark runs plus 30 Package~2
ablation runs) combines bounded parallelism ($W=6$), batch mutant killing
($B=3$), adaptive early stopping, and C2 v2 hardening to cut wall-clock time
by \textbf{90.34\%} (\textbf{10.35$\times$}: $63.22 \rightarrow \mathbf{6.11}$
min/repo, $p_{\text{adj}} = 7.64 \times 10^{-6}$), spends \textbf{24.89\%}
less than \texttt{v2\_pure\_llm} ($p_{\text{adj}} = 9.54 \times 10^{-5}$),
leads cost efficiency (\textbf{16.36 MS/1\textcent} at \textbf{71.60\%}
MS\textsubscript{all}), isolates the contribution of parallelism
($3.20\times$), batching (+30.1\% time when disabled) and early stopping
(+26.5\%), raises counterfactual C2 precision from \textbf{33.33\%} to
\textbf{58.33\%} (\textbf{63.64\%} with multi-line \texttt{raise} AST, zero new
false negatives), and records \textbf{0/549} live Stage~2 false positives over
27,546 mutants.

\tableofcontents
\begingroup\sloppy
\listoftables
\listoffigures
\endgroup
\clearpage
\pagenumbering{arabic}
"""


def _preamble(lang: str) -> str:
    is_vi = lang == "vi"
    contents_lbl = "Mục lục" if is_vi else "Table of Contents"
    lot_lbl = "Danh mục bảng" if is_vi else "List of Tables"
    lof_lbl = "Danh mục hình vẽ" if is_vi else "List of Figures"
    chap_lbl = "Chương" if is_vi else "Chapter"
    bib_lbl = "Tài liệu tham khảo" if is_vi else "References"
    tab_lbl = "Bảng" if is_vi else "Table"
    fig_lbl = "Hình" if is_vi else "Figure"
    hdr_title = "Đề án Thạc sĩ KTPM -- PyMutRoute" if is_vi else "Master's Thesis -- PyMutRoute"
    cover_and_front = _COVER_FRONT_VI if is_vi else _COVER_FRONT_EN

    base = r"""\documentclass[12pt,a4paper]{report}
\usepackage[left=3.2cm,right=2.0cm,top=2.4cm,bottom=2.4cm,headheight=15pt]{geometry}
\usepackage{setspace}
\onehalfspacing
\usepackage{fontspec}
\IfFileExists{/winfonts/times.ttf}{%
  \setmainfont[
    Path=/winfonts/,
    BoldFont=timesbd.ttf,
    ItalicFont=timesi.ttf,
    BoldItalicFont=timesbi.ttf
  ]{times.ttf}%
  \setsansfont[
    Path=/winfonts/,
    BoldFont=arialbd.ttf,
    ItalicFont=ariali.ttf,
    BoldItalicFont=arialbi.ttf
  ]{arial.ttf}%
  \setmonofont[Path=/winfonts/, Scale=0.82, BoldFont=consolab.ttf]{consola.ttf}%
}{%
  \setmainfont{Liberation Serif}%
  \setsansfont{Liberation Sans}%
  \setmonofont[Scale=0.82]{Liberation Mono}%
}
\usepackage{microtype}
\usepackage{xurl}
\usepackage{amsmath,amssymb,amsfonts}
\usepackage[table]{xcolor}
\usepackage{booktabs}
\usepackage{tabularx}
\usepackage{longtable}
\usepackage{array}
\usepackage{graphicx}
\usepackage{listings}
\usepackage{cite}
\usepackage{flafter}
\usepackage{needspace}
\usepackage[section]{placeins}
\usepackage[labelfont=bf,font=small,skip=6pt]{caption}
\usepackage{titlesec}
\usepackage{fancyhdr}
\usepackage{tikz}
\usepackage{pgfplots}
\pgfplotsset{compat=1.18}
\usetikzlibrary{arrows.meta,positioning,shapes.geometric,fit,backgrounds}
\usepackage[hidelinks]{hyperref}

\definecolor{navyaccent}{HTML}{1B365D}
\definecolor{hdrbg}{HTML}{EBF1F6}
\definecolor{boxbg}{HTML}{F4F7FA}

\renewcommand{\contentsname}{__CONTENTS__}
\renewcommand{\listtablename}{__LOT__}
\renewcommand{\listfigurename}{__LOF__}
\renewcommand{\chaptername}{__CHAP__}
\renewcommand{\bibname}{__BIB__}
\renewcommand{\tablename}{__TAB__}
\renewcommand{\figurename}{__FIG__}

\emergencystretch=3em
\hyphenpenalty=400
\clubpenalty=10000
\widowpenalty=10000
\displaywidowpenalty=10000
\brokenpenalty=1000
\renewcommand{\topfraction}{0.9}
\renewcommand{\bottomfraction}{0.8}
\renewcommand{\textfraction}{0.1}
\renewcommand{\floatpagefraction}{0.75}
\renewcommand{\arraystretch}{1.24}

\titleformat{\chapter}[display]
  {\normalfont\huge\bfseries\color{navyaccent}}
  {\chaptername\ \thechapter}{12pt}{\Huge}[\vspace{4pt}\titlerule]
\titlespacing*{\chapter}{0pt}{10pt}{20pt}
\titleformat{\section}{\normalfont\Large\bfseries\color{navyaccent}}{\thesection}{1em}{}
\titleformat{\subsection}{\normalfont\large\bfseries\color{navyaccent!85!black}}{\thesubsection}{1em}{}

\pagestyle{fancy}
\fancyhf{}
\renewcommand{\chaptermark}[1]{\markboth{\thechapter.\ #1}{}}
\fancyhead[L]{\parbox[b]{0.64\textwidth}{\raggedright\footnotesize\itshape\leftmark}}
\fancyhead[R]{\footnotesize\itshape __HDR__}
\fancyfoot[C]{\small\thepage}
\renewcommand{\headrulewidth}{0.4pt}
\fancypagestyle{plain}{\fancyhf{}\fancyfoot[C]{\small\thepage}\renewcommand{\headrulewidth}{0pt}}

\lstset{
  basicstyle=\ttfamily\footnotesize,
  breaklines=true,
  breakatwhitespace=true,
  columns=flexible,
  keepspaces=true,
  frame=single,
  rulecolor=\color{navyaccent!40},
  backgroundcolor=\color{boxbg},
  showstringspaces=false,
  xleftmargin=4pt,
  xrightmargin=4pt
}

\makeatletter
\newsavebox{\pmr@qbox}
\newenvironment{thesisquote}{%
  \par\smallskip\noindent
  \begin{lrbox}{\pmr@qbox}%
    \begin{minipage}[c]{\dimexpr\textwidth-18pt\relax}\small\setlength{\parskip}{3pt}%
}{%
    \end{minipage}%
  \end{lrbox}%
  \begingroup
  \setlength{\fboxsep}{0pt}%
  \colorbox{boxbg}{%
    \textcolor{navyaccent}{\rule[\dimexpr-\dp\pmr@qbox-6pt\relax]{3pt}{\dimexpr\ht\pmr@qbox+\dp\pmr@qbox+12pt\relax}}%
    \hspace{6pt}\usebox{\pmr@qbox}\hspace{6pt}%
  }%
  \endgroup
  \par\medskip
}
\makeatother

\begin{document}
"""
    base = (
        base.replace("__CONTENTS__", contents_lbl)
        .replace("__LOT__", lot_lbl)
        .replace("__LOF__", lof_lbl)
        .replace("__CHAP__", chap_lbl)
        .replace("__BIB__", bib_lbl)
        .replace("__TAB__", tab_lbl)
        .replace("__FIG__", fig_lbl)
        .replace("__HDR__", hdr_title)
    )
    return base + cover_and_front


EPILOGUE = r"""
\clearpage
\bibliographystyle{IEEEtran}
\bibliography{../paper/refs}
\end{document}
"""


def _apply_replacements(template: str, mapping: dict[str, str]) -> str:
    out = template
    for key, val in mapping.items():
        out = out.replace(key, val)
    return out


def _tikz_diagram(idx: int, lang: str) -> str:
    """Return one of 5 native crisp UML/architecture TikZ diagrams for Chapter 2."""
    vi = lang == "vi"
    if idx == 1:
        tpl = r"""\begin{figure}[!htbp]
\centering
\resizebox{\textwidth}{!}{%
\begin{tikzpicture}[
  font=\sffamily\footnotesize,
  actor/.style={
    draw=navyaccent, thick, fill=hdrbg, rounded corners=4pt,
    minimum width=3.4cm, minimum height=0.95cm, align=center
  },
  uc/.style={
    draw=navyaccent!85, fill=boxbg, ellipse,
    minimum width=4.6cm, minimum height=0.82cm, align=center
  },
  core/.style={
    draw=navyaccent, thick, fill=orange!10, rounded corners=4pt,
    text width=2.8cm, minimum height=5.8cm, align=center
  },
  arr/.style={->, >=Stealth, draw=navyaccent!85, thick},
  inc/.style={->, >=Stealth, dashed, draw=teal!75!black, thick}
]
  % System boundary
  \draw[dashed, thick, draw=navyaccent!50, fill=white, rounded corners=6pt]
    (3.7,-2.45) rectangle (14.1, 4.15);
  \node[font=\sffamily\small\bfseries, text=navyaccent] at (8.9, 3.82) {__SYS__};

  % Actors cleanly aligned on left (zero crossing edges)
  \node[actor] (dev) at (0.6, 2.2) {__DEV__};
  \node[actor] (res) at (0.6, 0.2) {__RES__};
  \node[actor] (ci)  at (0.6,-1.7) {__CI__};

  % Stacked use cases inside boundary
  \node[uc] (u1) at (6.7, 3.0) {__U1__};
  \node[uc] (u4) at (6.7, 1.9) {__U4__};
  \node[uc] (u5) at (6.7, 0.7) {__U5__};
  \node[uc] (u3) at (6.7,-0.5) {__U3__};
  \node[uc] (u2) at (6.7,-1.7) {__U2__};

  % Core engine block spanning right side inside boundary
  \node[core] (pipe) at (12.1, 0.65) {\textbf{__PIPE__}};

  % Actor associations (left-to-right, monotonic, zero intersections)
  \draw[arr] (dev.east) -- (u1.west);
  \draw[arr] (dev.east) -- (u4.west);
  \draw[arr] (dev.east) -- (u5.west);
  \draw[arr] (res.east) -- (u5.west);
  \draw[arr] (res.east) -- (u3.west);
  \draw[arr] (ci.east)  -- (u2.west);

  % Orthogonal include arrows cleanly into core.west
  \draw[inc] (u1.east) --
    node[above, font=\sffamily\tiny] {\textit{<<include>>}} (u1.east -| pipe.west);
  \draw[inc] (u3.east) --
    node[above, font=\sffamily\tiny] {\textit{<<include>>}} (u3.east -| pipe.west);
  \draw[inc] (u2.east) --
    node[above, font=\sffamily\tiny] {\textit{<<include>>}} (u2.east -| pipe.west);
\end{tikzpicture}%
}
\caption{__CAP__}
\end{figure}
"""
        return _apply_replacements(
            tpl,
            {
                "__CAP__": (
                    "Sơ đồ ca sử dụng (Use Case) tổng quan hệ thống PyMutRoute."
                    if vi
                    else "System-level Use Case diagram for PyMutRoute."
                ),
                "__SYS__": ("Hệ thống PyMutRoute v0.2.0" if vi else "PyMutRoute v0.2.0 System"),
                "__DEV__": "Lập trình viên Python" if vi else "Python Developer",
                "__CI__": "Kỹ sư CI/CD" if vi else "CI/CD Engineer",
                "__RES__": "Nhà nghiên cứu" if vi else "Researcher",
                "__U1__": "UC-01: Sinh test CLI" if vi else "UC-01: CLI Test Gen",
                "__U2__": "UC-02: PR GitHub Action",
                "__U3__": "UC-03: Chạy RQ1--RQ4" if vi else "UC-03: Run RQ1--RQ4",
                "__U4__": "UC-04: Web Dashboard",
                "__U5__": "UC-05: Dự toán USD" if vi else "UC-05: Cost Estimator",
                "__PIPE__": (
                    r"Lõi điều phối\\[4pt]C1 (Cắt lát)\\+ Pha A/B\\(C2 + C3)"
                    if vi
                    else r"Core Engine\\[4pt]C1 (Slicer)\\+ Phase A/B\\(C2 + C3)"
                ),
            },
        )
    if idx == 2:
        tpl = r"""\begin{figure}[!htbp]
\centering
\resizebox{\textwidth}{!}{%
\begin{tikzpicture}[
  font=\sffamily\scriptsize,
  band/.style={
    draw=navyaccent, thick, rounded corners=4pt,
    minimum width=15.0cm, minimum height=1.55cm
  },
  mod/.style={
    draw=navyaccent!60, fill=white, rounded corners=2.5pt,
    minimum width=3.3cm, minimum height=0.72cm, align=center, inner sep=3pt
  },
  title/.style={font=\sffamily\footnotesize\bfseries, text=navyaccent, anchor=north},
  arr/.style={->, >=Stealth, very thick, draw=navyaccent}
]
  % Layer 1
  \node[band, fill=hdrbg] (b1) at (0, 6.9) {};
  \node[title] at (b1.north) [yshift=-2pt] {__L1T__};
  \node[mod, minimum width=4.4cm] at (-4.8, 6.65)
    {\textbf{Typer CLI}\\\texttt{init / run / report}};
  \node[mod, minimum width=4.4cm] at ( 0.0, 6.65)
    {\textbf{Streamlit UI}\\\texttt{dashboard/app.py}};
  \node[mod, minimum width=4.4cm] at ( 4.8, 6.65)
    {\textbf{GitHub Action}\\\texttt{action.yml (CI/PR)}};

  % Layer 2
  \node[band, fill=boxbg] (b2) at (0, 4.6) {};
  \node[title] at (b2.north) [yshift=-2pt] {__L2T__};
  \node[mod, minimum width=4.4cm] at (-4.8, 4.35)
    {\textbf{Pipeline Runner}\\\texttt{pipeline.py}};
  \node[mod, minimum width=4.4cm] at ( 0.0, 4.35)
    {\textbf{TestGenAgent}\\\texttt{Phase A / Phase B}};
  \node[mod, minimum width=4.4cm] at ( 4.8, 4.35)
    {\textbf{Config \& State}\\\texttt{Pydantic v2 + Checkpts}};

  % Layer 3
  \node[band, fill=teal!8] (b3) at (0, 2.3) {};
  \node[title] at (b3.north) [yshift=-2pt] {__L3T__};
  \node[mod, minimum width=3.35cm] at (-5.4, 2.05)
    {\textbf{C1: Slicer}\\\texttt{slicer/ (AST/CG)}};
  \node[mod, minimum width=3.35cm] at (-1.8, 2.05)
    {\textbf{C2: Equiv. Filter}\\\texttt{AST + SLM (S1+S2)}};
  \node[mod, minimum width=3.35cm] at ( 1.8, 2.05)
    {\textbf{C3 / P4.8 Router}\\\texttt{Cascaded + XGB}};
  \node[mod, minimum width=3.35cm] at ( 5.4, 2.05)
    {\textbf{P4.9: Smells}\\\texttt{Detector + Gate}};

  % Layer 4
  \node[band, fill=orange!10] (b4) at (0, 0.0) {};
  \node[title] at (b4.north) [yshift=-2pt] {__L4T__};
  \node[mod, minimum width=3.35cm] at (-5.4,-0.25)
    {\textbf{Sandbox Runner}\\\texttt{pytest-cov / SIGKILL}};
  \node[mod, minimum width=3.35cm] at (-1.8,-0.25)
    {\textbf{Mutmut Engine}\\\texttt{mutmut 3.8.1 AST}};
  \node[mod, minimum width=3.35cm] at ( 1.8,-0.25)
    {\textbf{Model Transport}\\\texttt{OpenAICompatClient}};
  \node[mod, minimum width=3.35cm] at ( 5.4,-0.25)
    {\textbf{Audit Logger}\\\texttt{SHA-256 JSONL}};

  \draw[arr] (b1.south) -- (b2.north);
  \draw[arr] (b2.south) -- (b3.north);
  \draw[arr] (b3.south) -- (b4.north);
\end{tikzpicture}%
}
\caption{__CAP__}
\end{figure}
"""
        return _apply_replacements(
            tpl,
            {
                "__CAP__": (
                    "Kiến trúc phân lớp 4 tầng hướng giao diện của gói pymutroute."
                    if vi
                    else "Four-layer interface-driven package architecture of pymutroute."
                ),
                "__L1T__": (
                    r"Tầng 1 --- Giao diện người dùng \& CI/CD (Presentation)"
                    if vi
                    else r"Layer 1 --- User \& CI/CD Interfaces (Presentation)"
                ),
                "__L2T__": (
                    r"Tầng 2 --- Điều phối luồng sinh \& sửa lỗi (Orchestration)"
                    if vi
                    else r"Layer 2 --- Workflow Orchestration"
                ),
                "__L3T__": (
                    r"Tầng 3 --- Lõi thuật toán khoa học (C1, C2, C3, P4.8, P4.9)"
                    if vi
                    else r"Layer 3 --- Scientific Core Algorithms (C1, C2, C3, P4.8, P4.9)"
                ),
                "__L4T__": (
                    r"Tầng 4 --- Hạ tầng thực thi cô lập \& Giao tiếp mô hình"
                    if vi
                    else r"Layer 4 --- Sandboxed Execution \& Model Infrastructure"
                ),
            },
        )
    if idx == 3:
        tpl = r"""\begin{figure}[!htbp]
\centering
\resizebox{\textwidth}{!}{%
\begin{tikzpicture}[
  font=\sffamily\scriptsize,
  proto/.style={
    draw=navyaccent, thick, rounded corners=3pt, fill=hdrbg,
    text width=4.3cm, minimum height=1.1cm, align=center, inner sep=4pt
  },
  impl/.style={
    draw=navyaccent!75, rounded corners=3pt, fill=boxbg,
    text width=4.3cm, minimum height=1.0cm, align=center, inner sep=4pt
  },
  realize/.style={-{Triangle[open, length=6pt, width=5pt]}, dashed, draw=navyaccent, thick}
]
  % Row 1: ModelClient, ContextSlicer, TestRunner
  \node[proto] (p1) at (-5.2, 5.4)
    {\textit{<<Protocol>>}\\\textbf{ModelClient}\\\texttt{complete(messages, ...)}};
  \node[impl]  (i1) at (-5.2, 3.6)
    {\textbf{OpenAICompat} / \textbf{FakeClient}\\\texttt{\_LoggingModelClientProxy}};
  \draw[realize] (i1.north) -- (p1.south);

  \node[proto] (p2) at (0.0, 5.4)
    {\textit{<<Protocol>>}\\\textbf{ContextSlicer}\\\texttt{slice(symbol, budget)}};
  \node[impl]  (i2) at (0.0, 3.6)
    {\textbf{CallGraphSlicer (C1)}\\\texttt{RepoSymbolIndex} (1--2 hops)};
  \draw[realize] (i2.north) -- (p2.south);

  \node[proto] (p3) at (5.2, 5.4)
    {\textit{<<Protocol>>}\\\textbf{TestRunner}\\\texttt{run\_tests(repo, suite)}};
  \node[impl]  (i3) at (5.2, 3.6)
    {\textbf{PytestSandboxRunner}\\\texttt{pytest-cov} + \texttt{SIGKILL}};
  \draw[realize] (i3.north) -- (p3.south);

  % Row 2: MutationEngine, EquivalenceFilter, RoutingPolicy
  \node[proto] (p4) at (-5.2, 1.8)
    {\textit{<<Protocol>>}\\\textbf{MutationEngine}\\\texttt{run\_mutants(repo, suite)}};
  \node[impl]  (i4) at (-5.2, 0.0)
    {\textbf{MutmutEngine}\\\texttt{mutmut 3.8.1} AST Span Map};
  \draw[realize] (i4.north) -- (p4.south);

  \node[proto] (p5) at (0.0, 1.8)
    {\textit{<<Protocol>>}\\\textbf{EquivalenceFilter}\\\texttt{is\_equivalent(mutant)}};
  \node[impl]  (i5) at (0.0, 0.0)
    {\textbf{AstRules + SlmFilter (C2)}\\5 AST Rules (\$0) $\rightarrow$ SLM};
  \draw[realize] (i5.north) -- (p5.south);

  \node[proto] (p6) at (5.2, 1.8)
    {\textit{<<Protocol>>}\\\textbf{RoutingPolicy}\\\texttt{decide(state, budget)}};
  \node[impl]  (i6) at (5.2, 0.0)
    {\textbf{Cascaded (C3)} / \textbf{XGB (P4.8)}\\$(k,m,T)$ + Budget Guard};
  \draw[realize] (i6.north) -- (p6.south);
\end{tikzpicture}%
}
\caption{__CAP__}
\end{figure}
"""
        return _apply_replacements(
            tpl,
            {
                "__CAP__": (
                    "Thiết kế lớp với đầy đủ 6 Protocol và mẫu Strategy/Proxy trong lõi PyMutRoute."
                    if vi
                    else "Complete 6-Protocol interface design and Strategy/Proxy patterns in core."
                )
            },
        )
    if idx == 4:
        tpl = r"""\begin{figure}[!htbp]
\centering
\resizebox{\textwidth}{!}{%
\begin{tikzpicture}[
  font=\sffamily\scriptsize,
  part/.style={
    draw=navyaccent, thick, rounded corners=3pt, fill=hdrbg,
    minimum width=2.45cm, minimum height=0.72cm, align=center
  },
  life/.style={dashed, draw=navyaccent!50, thick},
  msg/.style={->, >=Stealth, thick, draw=navyaccent},
  ret/.style={->, >=Stealth, dashed, thick, draw=teal!75!black},
  lbl/.style={fill=white, inner sep=1.5pt, font=\sffamily\tiny}
]
  \node[part] (p1) at ( 0.0, 7.8) {\textbf{Pipeline}};
  \node[part] (p2) at ( 3.4, 7.8) {\textbf{Slicer (C1)}};
  \node[part] (p3) at ( 6.8, 7.8) {\textbf{Agent + C3}};
  \node[part] (p4) at (10.2, 7.8) {\textbf{Sandbox}};
  \node[part] (p5) at (13.6, 7.8) {\textbf{Mutmut + C2}};

  \draw[life] (p1.south) -- ( 0.0,-0.4);
  \draw[life] (p2.south) -- ( 3.4,-0.4);
  \draw[life] (p3.south) -- ( 6.8,-0.4);
  \draw[life] (p4.south) -- (10.2,-0.4);
  \draw[life] (p5.south) -- (13.6,-0.4);

  % Phase background frames
  \begin{scope}[on background layer]
    \draw[draw=navyaccent!45, fill=boxbg, rounded corners=3pt]
      (-0.35, 3.55) rectangle (10.85, 5.60);
    \node[anchor=north west, font=\sffamily\tiny\bfseries, text=navyaccent]
      at (-0.25, 5.52) {__PA__};
    \draw[draw=teal!60!black, fill=teal!5, rounded corners=3pt]
      (-0.35, 0.35) rectangle (14.2, 3.30);
    \node[anchor=north west, font=\sffamily\tiny\bfseries, text=teal!75!black]
      at (-0.25, 3.23) {__PB__};
  \end{scope}

  \draw[msg] ( 0.0, 6.85) -- node[lbl, above] {1. \texttt{slice(s, B\_ctx)}} ( 3.4, 6.85);
  \draw[ret] ( 3.4, 6.20) -- node[lbl, above] {2. \texttt{CodeContext} + $\sigma$} ( 0.0, 6.20);
  \draw[msg] ( 0.0, 4.65) --
    node[lbl, above] {3. \texttt{Route(state)} $\rightarrow$ SLM / LLM} ( 6.8, 4.65);
  \draw[msg] ( 6.8, 3.90) --
    node[lbl, above] {4. \texttt{pytest + cov} $\rightarrow t^\star$} (10.2, 3.90);

  \draw[msg] ( 6.8, 2.75) -- node[lbl, above] {5. \texttt{mutmut(covered\_only)}} (13.6, 2.75);
  \draw[ret] (13.6, 2.05) -- node[lbl, above] {6. __M6__} ( 6.8, 2.05);
  \draw[msg] ( 6.8, 1.35) -- node[lbl, above] {7. __M7__} (10.2, 1.35);
  \draw[ret] ( 6.8, 0.65) -- node[lbl, above] {8. __M8__} ( 0.0, 0.65);
\end{tikzpicture}%
}
\caption{__CAP__}
\end{figure}
"""
        return _apply_replacements(
            tpl,
            {
                "__CAP__": (
                    "Biểu đồ trình tự UML chu trình xử lý ký hiệu qua C1, Pha A, B và C3."
                    if vi
                    else "UML sequence diagram across C1, Phase A, Phase B (C2), and C3."
                ),
                "__PA__": (
                    r"Pha A: Sinh \& Sửa theo độ phủ (C3 + Budget Guard)"
                    if vi
                    else "Phase A: Coverage Loop (C3 + Budget Guard)"
                ),
                "__PB__": (
                    "Pha B: Kiểm thử đột biến + Bộ lọc C2 + Diệt mutant"
                    if vi
                    else "Phase B: Mutation + C2 Filter + Mutant Killing"
                ),
                "__M6__": r"\texttt{M\_act} (AST \$0 $\rightarrow$ SLM $T{=}0$)",
                "__M7__": (
                    "Diệt mutant (không tụt độ phủ)" if vi else "Kill mutant (no cov regression)"
                ),
                "__M8__": (
                    r"Lưu $t^\star$ + \texttt{checkpoint.jsonl}"
                    if vi
                    else r"Commit $t^\star$ + \texttt{checkpoint.jsonl}"
                ),
            },
        )
    tpl = r"""\begin{figure}[!htbp]
\centering
\resizebox{\textwidth}{!}{%
\begin{tikzpicture}[
  font=\sffamily\footnotesize,
  nodebox/.style={
    draw=navyaccent, thick, rounded corners=4pt,
    text width=5.6cm, minimum height=1.35cm, align=center, inner sep=6pt
  },
  arr/.style={<->, >=Stealth, thick, draw=navyaccent},
  tag/.style={fill=white, inner sep=1.5pt, font=\sffamily\tiny, text=navyaccent!85}
]
  \node[nodebox, fill=hdrbg]     (a) at (-4.3, 2.2) {__H1__};
  \node[nodebox, fill=boxbg]     (b) at ( 4.3, 2.2) {__H2__};
  \node[nodebox, fill=teal!10]   (c) at (-4.3,-1.6) {__H3__};
  \node[nodebox, fill=orange!10] (d) at ( 4.3,-1.6) {__H4__};

  \draw[arr] (a.east) -- node[tag, above] {Subprocess / Mount} (b.west);
  \draw[arr] (a.south) -- node[tag, left] {OpenAI HTTPS / Tunnel} (c.north);
  \draw[arr] ([xshift=1.4cm]a.south) -- ++(0,-0.85cm) -|
    node[tag, pos=0.25, fill=white] {HTTPS API + USD Cap} (d.north);
\end{tikzpicture}%
}
\caption{__CAP__}
\end{figure}
"""
    return _apply_replacements(
        tpl,
        {
            "__CAP__": (
                "Kiến trúc triển khai vật lý giữa máy trạm, hộp cát Docker và hai tầng mô hình."
                if vi
                else "Physical deployment topology across host, Docker sandbox, and LLM tiers."
            ),
            "__H1__": (
                r"\textbf{Máy trạm / CI Runner}\\CLI, Dashboard, Lõi C1/C2-S1/C3"
                if vi
                else r"\textbf{Host / CI Runner}\\CLI, Dashboard, Core C1/C2-S1/C3"
            ),
            "__H2__": (
                r"\textbf{Hộp cát Docker (\texttt{-{}-network=none})}"
                r"\\\texttt{pytest}, \texttt{mutmut}, \texttt{SIGKILL}"
                if vi
                else r"\textbf{Docker Sandbox (\texttt{-{}-network=none})}"
                r"\\\texttt{pytest}, \texttt{mutmut}, \texttt{SIGKILL}"
            ),
            "__H3__": (
                r"\textbf{Tầng 1: GPU Ollama (Colab T4)}"
                r"\\\texttt{Qwen2.5-Coder-7B-Instruct} (\$0)"
                if vi
                else r"\textbf{Tier 1: GPU Ollama (Colab T4)}"
                r"\\\texttt{Qwen2.5-Coder-7B-Instruct} (\$0)"
            ),
            "__H4__": (
                r"\textbf{Tầng 2: Frontier LLM API}\\\texttt{deepseek-v4-pro} (Khi leo thang)"
                if vi
                else r"\textbf{Tier 2: Frontier LLM API}\\\texttt{deepseek-v4-pro} (Escalated)"
            ),
        },
    )


def _tikz_ch3_pipeline(lang: str) -> str:
    """Return crisp orthogonal C1-C2-C3 synergistic pipeline TikZ figure for Chapter 3."""
    vi = lang == "vi"
    tpl = r"""\begin{figure}[!htbp]
\centering
\resizebox{\textwidth}{!}{%
\begin{tikzpicture}[
  node distance=5mm and 6mm,
  font=\sffamily\scriptsize,
  box/.style={
    draw=navyaccent!75, rounded corners=3pt, fill=boxbg,
    align=center, minimum height=11mm, inner sep=4pt
  },
  core/.style={
    draw=navyaccent, thick, rounded corners=3pt, fill=hdrbg,
    align=center, minimum height=11.5mm, inner sep=4pt
  },
  tier1/.style={
    draw=teal!70!black, thick, rounded corners=3pt, fill=teal!8,
    align=center, minimum height=9.5mm, inner sep=4pt
  },
  tier2/.style={
    draw=orange!75!black, thick, rounded corners=3pt, fill=orange!10,
    align=center, minimum height=9.5mm, inner sep=4pt
  },
  arr/.style={->, >=Stealth, thick, draw=navyaccent!85}
]
  \node[box, minimum width=24mm] (repo) {__R0__};
  \node[core, right=of repo, minimum width=34mm] (c1) {__C1__};
  \node[box, right=of c1, minimum width=30mm] (phaseA) {__PA__};
  \node[core, right=of phaseA, minimum width=36mm] (c2) {__C2__};
  \node[box, right=of c2, minimum width=25mm] (out) {__OUT__};

  \node[core, below=14mm of phaseA, xshift=14mm, minimum width=53mm] (c3) {__C3__};
  \node[tier1, left=9mm of c3, minimum width=36mm] (slm) {__T1__};
  \node[tier2, right=9mm of c3, minimum width=36mm] (llm) {__T2__};

  \draw[arr] (repo) -- (c1);
  \draw[arr] (c1) -- (phaseA);
  \draw[arr] (phaseA) -- (c2);
  \draw[arr] (c2) -- (out);
  \draw[arr] (c1.south) -- ++(0,-4.8mm) -|
    node[pos=0.25, fill=white, inner sep=1pt, font=\sffamily\tiny] {$\sigma$}
    ([xshift=-20mm]c3.north);
  \draw[arr, <->] (phaseA.south) -- (phaseA.south |- c3.north);
  \draw[arr, <->] (c2.south) -- ++(0,-4.8mm) -| ([xshift=18mm]c3.north);
  \draw[arr, <->] (c3.west) -- (slm.east);
  \draw[arr, <->] (c3.east) -- (llm.west);
\end{tikzpicture}%
}
\caption{__CAP__}
\end{figure}
"""
    return _apply_replacements(
        tpl,
        {
            "__CAP__": (
                "Kiến trúc hiệp đồng đầu-cuối PyMutRoute tích hợp C1, Pha A, Pha B (C2) và C3."
                if vi
                else "End-to-end synergistic architecture uniting C1, Phase A, B (C2), and C3."
            ),
            "__R0__": (
                r"\textbf{Kho mã đa tệp}\\Python AST +\\Đồ thị lời gọi"
                if vi
                else r"\textbf{Multi-File Repo}\\Python AST +\\Call Graph"
            ),
            "__C1__": (
                r"\textbf{C1: Bộ cắt lát ngữ cảnh}\\Phân giải import/re-export"
                r"\\Ngân sách $B_{\text{ctx}}$, $\sigma$"
                if vi
                else r"\textbf{C1: Context Slicer}\\Relative/re-export AST"
                r"\\Budget $B_{\text{ctx}}$, score $\sigma$"
            ),
            "__PA__": (
                r"\textbf{Pha A: Sinh \& Sửa}\\Độ phủ dòng/nhánh\\(\texttt{pytest-cov})"
                if vi
                else r"\textbf{Phase A: Coverage}\\Generate \& repair\\(\texttt{pytest-cov})"
            ),
            "__C2__": (
                r"\textbf{Pha B + Bộ lọc C2}\\\texttt{mutmut} (dòng đã phủ)"
                r"\\AST (\$0) $\rightarrow$ SLM ($T{=}0$)"
                if vi
                else r"\textbf{Phase B + C2 Filter}\\\texttt{mutmut} (covered lines)"
                r"\\AST (\$0) $\rightarrow$ SLM ($T{=}0$)"
            ),
            "__OUT__": (
                r"\textbf{Bộ test đã xác minh}\\Pass 100\% +\\Nhật ký SHA-256"
                if vi
                else r"\textbf{Verified Suite}\\100\% passing +\\SHA-256 JSONL"
            ),
            "__C3__": (
                r"\textbf{C3: Bộ định tuyến phân tầng \& Budget Guard}"
                r"\\$f_{\text{fail}}\ge k \;\lor\; r_{\text{mut}}\ge m \;\lor\; \sigma\ge T$"
                r" \;|\; Trần $c < C_{\max}$"
                if vi
                else r"\textbf{C3: Cascaded Router \& Budget Guard}"
                r"\\$f_{\text{fail}}\ge k \;\lor\; r_{\text{mut}}\ge m \;\lor\; \sigma\ge T$"
                r" \;|\; Cap $c < C_{\max}$"
            ),
            "__T1__": (
                r"\textbf{Tầng 1: SLM 7B cục bộ}\\\texttt{Qwen2.5-Coder-7B}"
                r"\\(\$0,00 API, \texttt{temp=0.2/0.0})"
                if vi
                else r"\textbf{Tier 1: Local 7B SLM}\\\texttt{Qwen2.5-Coder-7B}"
                r"\\(\$0.00 API, \texttt{temp=0.2/0.0})"
            ),
            "__T2__": (
                r"\textbf{Tầng 2: Frontier LLM}\\\texttt{deepseek-v4-pro}\\Chỉ gọi khi leo thang"
                if vi
                else r"\textbf{Tier 2: Frontier LLM}\\\texttt{deepseek-v4-pro}\\Escalated only"
            ),
        },
    )


def _pgfplots_pareto(lang: str) -> str:
    vi = lang == "vi"
    tpl = r"""\begin{figure}[!htbp]
\centering
\begin{tikzpicture}
\begin{axis}[
  width=0.88\textwidth,
  height=6.5cm,
  xlabel={__XLAB__},
  ylabel={__YLAB__},
  xmin=-0.15, xmax=2.12,
  ymin=-6, ymax=90,
  grid=both,
  grid style={gray!20},
  tick label style={font=\small},
  label style={font=\small},
]
  \addplot[dashed, thick, color=navyaccent]
    coordinates {(0.0, 8.77) (0.9758, 57.61) (1.3112, 71.06)};
  \addplot[only marks, mark=*, mark size=3pt, color=navyaccent]
    coordinates {(0.0, 8.77) (0.9758, 57.61) (1.3112, 71.06)};
  \addplot[only marks, mark=triangle*, mark size=3.3pt, color=red!75!black]
    coordinates {(0.0, 4.59) (1.7488, 68.82)};
  \draw[thin, navyaccent!60] (axis cs:0.0,8.77) -- (axis cs:0.34,14.5);
  \node[anchor=west, font=\footnotesize] at (axis cs:0.36,14.5) {__PYN__};
  \draw[thin, red!60] (axis cs:0.0,4.59) -- (axis cs:0.34,1.5);
  \node[anchor=west, font=\footnotesize, text=red!75!black] at (axis cs:0.36,1.5) {__DSLM__};
  \draw[thin, navyaccent!60] (axis cs:0.9758,57.61) -- (axis cs:0.90,61.0);
  \node[anchor=east, font=\footnotesize] at (axis cs:0.89,61.5) {__COV__};
  \node[anchor=south, font=\footnotesize\bfseries, text=navyaccent]
    at (axis cs:1.30,77.0) {__FULL__};
  \draw[thin, red!60] (axis cs:1.7488,68.82) -- (axis cs:1.74,51.0);
  \node[anchor=north east, align=center, font=\footnotesize, text=red!75!black]
    at (axis cs:2.08,50.5) {__DLLM__};
\end{axis}
\end{tikzpicture}
\caption{__CAP__}
\end{figure}
"""
    return _apply_replacements(
        tpl,
        {
            "__XLAB__": (
                "Chi phí API Tầng~2 trung bình mỗi đợt 20 dự án (USD)"
                if vi
                else "Mean Tier~2 API Cost per 20-Project Run (USD)"
            ),
            "__YLAB__": (
                r"Điểm đột biến TB MS\textsubscript{all} (\%)"
                if vi
                else r"Mean Mutation Score MS\textsubscript{all} (\%)"
            ),
            "__PYN__": r"Pynguin (\$0,00; 8,8\%)" if vi else r"Pynguin (\$0.00; 8.8\%)",
            "__COV__": r"CoverUp (\$0,98; 57,6\%)" if vi else r"CoverUp (\$0.98; 57.6\%)",
            "__FULL__": (
                r"PyMutRoute Full (\$1,31; 71,1\%)" if vi else r"PyMutRoute Full (\$1.31; 71.1\%)"
            ),
            "__DSLM__": "Pure-SLM (Bị trị)" if vi else "Pure-SLM (Dominated)",
            "__DLLM__": (
                r"Pure-LLM\\(\$1,75; 68,8\%; Bị trị)"
                if vi
                else r"Pure-LLM\\(\$1.75; 68.8\%; Dominated)"
            ),
            "__CAP__": (
                "Biên tối ưu Pareto giữa Chi phí API và Điểm đột biến trên 300 lượt MultiFileTest."
                if vi
                else "Cost--Effectiveness Pareto Frontier across 300 MultiFileTest runs."
            ),
        },
    )


def _pgfplots_sensitivity(lang: str) -> str:
    vi = lang == "vi"
    tpl = r"""\begin{figure}[!htbp]
\centering
\begin{tikzpicture}
\begin{axis}[
  ybar,
  bar width=14pt,
  width=0.88\textwidth,
  height=6.2cm,
  enlarge x limits=0.14,
  ylabel={MS\textsubscript{all} (\%) / Time ($\times 100$\,s)},
  symbolic x coords={(1.1.5),(2.1.5)*,(3.1.5),(2.2.5),(2.1.3),(2.1.8)},
  xtick=data,
  xticklabels={$k=1$,__DEF__,$k=3$,$m=2$,$T=3$,$T=8$},
  ymin=0, ymax=104,
  grid=major,
  grid style={gray!20},
  legend style={at={(0.5,1.03)}, anchor=south, legend columns=2, font=\small, draw=none},
  tick label style={font=\small},
  label style={font=\small},
]
  \addplot[fill=navyaccent!75, draw=navyaccent] coordinates {
    ((1.1.5),81.62) ((2.1.5)*,77.63) ((3.1.5),74.09)
    ((2.2.5),79.27) ((2.1.3),77.91) ((2.1.8),52.33)
  };
  \addplot[fill=orange!75, draw=orange!80!black] coordinates {
    ((1.1.5),36.25) ((2.1.5)*,30.91) ((3.1.5),34.03)
    ((2.2.5),45.46) ((2.1.3),38.46) ((2.1.8),37.72)
  };
  \legend{__LEG1__, __LEG2__}
\end{axis}
\end{tikzpicture}
\caption{__CAP__}
\end{figure}
"""
    return _apply_replacements(
        tpl,
        {
            "__DEF__": "Mặc định" if vi else "Default",
            "__LEG1__": (
                r"MS\textsubscript{all} TB (\%)" if vi else r"Mean MS\textsubscript{all} (\%)"
            ),
            "__LEG2__": (
                r"Thời gian tổng ($\times 100$\,s)" if vi else r"Total Runtime ($\times 100$\,s)"
            ),
            "__CAP__": (
                "Quét độ nhạy 6 điểm theo trục quanh cấu hình mặc định $(k=2, m=1, T=5)$."
                if vi
                else "Six-point axial sensitivity sweep around default $(k=2, m=1, T=5)$."
            ),
        },
    )


def _pgfplots_v2_speed_cost_pareto(lang: str) -> str:
    vi = lang == "vi"
    tpl = r"""\begin{figure}[!htbp]
\centering
\begin{tikzpicture}
\begin{axis}[
  width=0.88\textwidth,
  height=6.5cm,
  xlabel={__XLAB__},
  ylabel={__YLAB__},
  xmin=0, xmax=72,
  ymin=0, ymax=92,
  grid=both,
  grid style={gray!20},
  tick label style={font=\small},
  label style={font=\small},
]
  \addplot[only marks, mark=*, mark size=3.3pt, color=navyaccent]
    coordinates {(6.11,71.60) (5.24,79.85)};
  \addplot[only marks, mark=square*, mark size=2.8pt, color=gray!80!black]
    coordinates {(63.22,71.06) (35.86,68.82) (8.70,57.61) (36.94,4.59) (4.81,8.77)};
  \draw[->, thick, teal!75!black, dashed] (axis cs:63.22,71.06)
    -- node[above, font=\footnotesize\bfseries]{__FASTER__} (axis cs:7.6,71.60);
  \node[anchor=west, font=\footnotesize\bfseries, text=navyaccent]
    at (axis cs:7.5,66.5) {v2\_full (\$__C1__)};
  \node[anchor=west, font=\footnotesize\bfseries, text=navyaccent]
    at (axis cs:6.8,82.0) {v2\_pure\_llm (\$__C2__)};
  \node[anchor=north, font=\footnotesize] at (axis cs:63.22,68.0) {v1\_full};
  \node[anchor=north, font=\footnotesize] at (axis cs:35.86,65.5) {v1\_llm\_only};
  \node[anchor=west, font=\footnotesize] at (axis cs:10.0,56.5) {CoverUp};
  \node[anchor=south, font=\footnotesize] at (axis cs:36.94,7.0) {v1\_slm};
  \node[anchor=west, font=\footnotesize] at (axis cs:6.2,10.5) {Pynguin};
\end{axis}
\end{tikzpicture}
\caption{__CAP__}
\end{figure}
"""
    return _apply_replacements(
        tpl,
        {
            "__XLAB__": (
                "Thời gian trung bình mỗi dự án (phút)" if vi else "Mean Runtime per Repo (min)"
            ),
            "__YLAB__": (
                r"MS\textsubscript{all} trung bình (\%)"
                if vi
                else r"Mean MS\textsubscript{all} (\%)"
            ),
            "__FASTER__": (r"nhanh hơn $10{,}35\times$" if vi else r"$10.35\times$ faster"),
            "__C1__": "2,63" if vi else "2.63",
            "__C2__": "3,50" if vi else "3.50",
            "__CAP__": (
                r"Biên tốc độ--điểm đột biến v2.0 trên 20 dự án (60 lượt/phương pháp): thời gian"
                r" giảm từ 63,22 xuống 6,11 phút/dự án, chi phí 60 lượt chỉ \$2,6260."
                if vi
                else r"v2.0 speed--mutation frontier across 20 repositories (60 runs/method):"
                r" latency drops from 63.22 to 6.11 min/repo at a 60-run API spend of \$2.6260."
            ),
        },
    )


def _pgfplots_v2_timing_breakdown(lang: str) -> str:
    vi = lang == "vi"
    tpl = r"""\begin{figure}[!htbp]
\centering
\begin{tikzpicture}
\begin{axis}[
  xbar stacked,
  bar width=16pt,
  width=0.88\textwidth,
  height=4.6cm,
  xmin=0, xmax=100,
  xlabel={__XLAB__},
  symbolic y coords={purellm,vfull},
  ytick=data,
  yticklabels={\texttt{pure\_llm},\texttt{v2\_full}},
  legend style={at={(0.5,1.05)}, anchor=south, legend columns=4, font=\footnotesize, draw=none},
  tick label style={font=\small},
  label style={font=\small},
]
  \addplot[fill=teal!75] coordinates {(36.73,vfull) (0.0,purellm)};
  \addplot[fill=navyaccent!80] coordinates {(26.99,vfull) (63.91,purellm)};
  \addplot[fill=orange!80] coordinates {(9.99,vfull) (11.77,purellm)};
  \addplot[fill=purple!60] coordinates {(8.89,vfull) (12.89,purellm)};
  \addplot[fill=cyan!60!black] coordinates {(8.31,vfull) (6.29,purellm)};
  \addplot[fill=red!65] coordinates {(5.01,vfull) (3.91,purellm)};
  \addplot[fill=gray!60] coordinates {(4.08,vfull) (1.22,purellm)};
  \legend{PA-SLM,PA-LLM,PB-LLM,MM-Init,PA-pytest,MM-Exec,__OTHER__}
\end{axis}
\end{tikzpicture}
\caption{__CAP__}
\end{figure}
"""
    return _apply_replacements(
        tpl,
        {
            "__XLAB__": (
                r"Tỷ trọng thời gian CPU cộng dồn trung bình (\%)"
                if vi
                else r"Share of Mean Additive CPU Time (\%)"
            ),
            "__OTHER__": "C2+Khác" if vi else "C2+Other",
            "__CAP__": (
                r"Cơ cấu thời gian CPU cộng dồn theo pha (60 lượt/phương pháp; \texttt{v2\_full}:"
                r" 1.570,5\,s CPU $\rightarrow$ 366,4\,s thực, $4{,}29\times$; \texttt{pure\_llm}:"
                r" 1.104,7\,s $\rightarrow$ 314,4\,s)."
                if vi
                else r"Per-phase additive CPU time composition (60 runs/method; \texttt{v2\_full}:"
                r" 1,570.5\,s CPU $\rightarrow$ 366.4\,s wall, $4.29\times$; \texttt{pure\_llm}:"
                r" 1,104.7\,s $\rightarrow$ 314.4\,s)."
            ),
        },
    )


def _pgfplots_v2_ablation_speedup(lang: str) -> str:
    vi = lang == "vi"
    tpl = r"""\begin{figure}[!htbp]
\centering
\begin{tikzpicture}
\begin{axis}[
  xbar,
  bar width=10pt,
  width=0.88\textwidth,
  height=6.0cm,
  xmin=0, xmax=118,
  xlabel={__XLAB__},
  symbolic y coords={noparallel,nobatch,noearlystop,vfull,trizone,nopersistent,purellm},
  ytick=data,
  yticklabels={\texttt{no\_parallel},\texttt{no\_batch},\texttt{no\_early\_stop},\texttt{v2\_full},\texttt{trizone},\texttt{no\_persistent},\texttt{pure\_llm}},
  nodes near coords,
  nodes near coords style={font=\footnotesize},
  grid=major,
  grid style={gray!20},
  tick label style={font=\small},
  label style={font=\small},
]
  \addplot[fill=navyaccent!75, draw=navyaccent] coordinates {
    (29.04,purellm) (29.23,nopersistent) (30.77,trizone) (31.31,vfull)
    (39.60,noearlystop) (40.74,nobatch) (100.06,noparallel)
  };
\end{axis}
\end{tikzpicture}
\caption{__CAP__}
\end{figure}
"""
    return _apply_replacements(
        tpl,
        {
            "__XLAB__": (
                "Tổng thời gian thực 6 dự án (phút)"
                if vi
                else "Total 6-Project Wall-Clock Time (min)"
            ),
            "__CAP__": (
                r"Ablation tốc độ cùng phần cứng trên 6 dự án lõi (\texttt{seed=42}, Colab L4):"
                r" bỏ song song hóa/bộ nhớ đệm làm chậm $3{,}20\times$ ($+219{,}6\%$)."
                if vi
                else r"Same-hardware speed ablation on 6 core repositories (\texttt{seed=42},"
                r" Colab L4): removing parallelism/caching costs $3.20\times$ latency"
                r" ($+219.6\%$)."
            ),
        },
    )


_PLAIN_CHAR_MAP: dict[str, str] = {
    r"\$": r"\$",
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "^": r"\textasciicircum{}",
    "\u2192": r"$\rightarrow$",
    "\u2190": r"$\leftarrow$",
    "\u2194": r"$\leftrightarrow$",
    "\u2265": r"$\ge$",
    "\u2264": r"$\le$",
    "\u00d7": r"$\times$",
    "\u00b1": r"$\pm$",
    "\u2208": r"$\in$",
    "\u2209": r"$\notin$",
    "\u2248": r"$\approx$",
    "\u2227": r"$\land$",
    "\u2228": r"$\lor$",
    "\u03ba": r"$\kappa$",
    "\u03c3": r"$\sigma$",
    "\u03c4": r"$\tau$",
    "\u03bc": r"$\mu$",
    "\u2205": r"$\varnothing$",
    "\u2212": r"$-$",
    "\u2014": r"---",
    "\u2013": r"--",
    "\u2705": r"\checkmark",
    "\u274c": r"---",
    "\U0001f7e2": r"[Good]",
    "\U0001f7e1": r"[Fair]",
    "\U0001f534": r"[Warn]",
}

_PLAIN_ESC_RE = re.compile(
    r"\\\$|[\\&%$#_{}^"
    "\u2192\u2190\u2194\u2265\u2264\u00d7\u00b1\u2208\u2209\u2248\u2227\u2228"
    "\u03ba\u03c3\u03c4\u03bc\u2205\u2212\u2014\u2013\u2705\u274c\U0001f7e2\U0001f7e1\U0001f534]"
)


def _escape_plain(text: str) -> str:
    """Escape plain-text LaTeX characters cleanly in a single pass without double-escaping."""
    return _PLAIN_ESC_RE.sub(lambda m: _PLAIN_CHAR_MAP[m.group(0)], text)


def _format_code(inner: str) -> str:
    """Render inline code cleanly with soft break hooks without splitting dunders."""
    cleaned = re.sub(r"\\([$_&%#])", r"\1", inner)
    brk = "\x00BRK\x00"
    dbrk = "\x00DBR\x00"
    cleaned = cleaned.replace("__", dbrk)
    for ch in ("/", ".", ":", "="):
        cleaned = cleaned.replace(ch, f"{ch}{brk}")
    if len(cleaned) > 12:
        cleaned = cleaned.replace("_", f"_{brk}")
        cleaned = re.sub(r"([a-z])([A-Z])", rf"\1{brk}\2", cleaned)
        cleaned = re.sub(r"(?<!-)-(?!-)", f"-{brk}", cleaned)
    escaped = _escape_plain(cleaned).replace("~", r"\textasciitilde{}")
    escaped = escaped.replace(dbrk, r"\_\_\penalty250\relax ")
    escaped = escaped.replace(brk, r"\penalty200\relax ")
    return f"\\texttt{{{escaped}}}"


_OUTER_TOKEN_RE = re.compile(
    r"(`\[cite:\s*([^\]]+)\]`"
    r"|\[cite:\s*([^\]]+)\]"
    r"|`[^`\n]+`"
    r"|\$\$[^$]+\$\$"
    r"|(?<!\\)\$[^$\n]+?(?<!\\)\$)"
)

_BOLD_ITALIC_RE = re.compile(r"\*\*\*([^\n]+?)\*\*\*(?!\*)")
_BOLD_RE = re.compile(r"(?<!\*)\*\*([^\n]+?)\*\*(?!\*)")
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+?)\*(?!\*)")


def _format_plain_and_italic(text: str) -> str:
    """Format single-star *italic* spans and plain text cleanly."""
    parts: list[str] = []
    pos = 0
    for match in _ITALIC_RE.finditer(text):
        if match.start() > pos:
            parts.append(_escape_plain(text[pos : match.start()]))
        parts.append(f"\\textit{{{_escape_plain(match.group(1))}}}")
        pos = match.end()
    if pos < len(text):
        parts.append(_escape_plain(text[pos:]))
    return "".join(parts)


def _format_bold_chunk(text: str) -> str:
    """Format **bold** (which may contain *italic*) and fallback to *italic*."""
    parts: list[str] = []
    pos = 0
    for match in _BOLD_RE.finditer(text):
        if match.start() > pos:
            parts.append(_format_plain_and_italic(text[pos : match.start()]))
        parts.append(f"\\textbf{{{_format_plain_and_italic(match.group(1))}}}")
        pos = match.end()
    if pos < len(text):
        parts.append(_format_plain_and_italic(text[pos:]))
    return "".join(parts)


def _format_emphasis_chunk(text: str) -> str:
    """Recursively render ***bold-italic***, **bold**, and *italic* without stray stars."""
    parts: list[str] = []
    pos = 0
    for match in _BOLD_ITALIC_RE.finditer(text):
        if match.start() > pos:
            parts.append(_format_bold_chunk(text[pos : match.start()]))
        parts.append(f"\\textbf{{\\textit{{{_format_plain_and_italic(match.group(1))}}}}}")
        pos = match.end()
    if pos < len(text):
        parts.append(_format_bold_chunk(text[pos:]))
    return "".join(parts)


def _format_inline(text: str) -> str:
    """Convert inline Markdown, math, code, and [cite: ...] spans cleanly to LaTeX."""
    # Protect code, math, and citations first so nested **...** wraps cleanly
    placeholders: dict[str, str] = {}
    counter = 0

    def _stash(latex_val: str) -> str:
        nonlocal counter
        key = f"PMRPH{counter}ENDPH"
        counter += 1
        placeholders[key] = latex_val
        return key

    def _sub_outer(match: re.Match[str]) -> str:
        tok = match.group(0)
        if tok.startswith("`[cite:") or tok.startswith("[cite:"):
            keys_raw = match.group(2) or match.group(3) or ""
            keys = ",".join(k.strip() for k in keys_raw.split(",") if k.strip())
            return _stash(f"\\cite{{{keys}}}")
        if tok.startswith("$$") or (tok.startswith("$") and tok.endswith("$")):
            return _stash(tok)
        if tok.startswith("`") and tok.endswith("`"):
            return _stash(_format_code(tok[1:-1]))
        return _stash(_escape_plain(tok))

    protected = _OUTER_TOKEN_RE.sub(_sub_outer, text)
    rendered = _format_emphasis_chunk(protected)
    for key, val in placeholders.items():
        rendered = rendered.replace(key, val)
    return rendered


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    cells: list[str] = []
    cur: list[str] = []
    in_code = False
    in_math = False
    i = 0
    while i < len(stripped):
        ch = stripped[i]
        if ch == "\\" and i + 1 < len(stripped):
            cur.append(ch)
            cur.append(stripped[i + 1])
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
        elif ch == "$" and not in_code:
            in_math = not in_math
        elif ch == "|" and not in_code and not in_math:
            cells.append("".join(cur).strip())
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    cells.append("".join(cur).strip())
    return cells


def _is_table_sep(line: str) -> bool:
    cells = _split_table_row(line)
    if not cells:
        return False
    return all(bool(re.fullmatch(r":?-{1,}:?", c.replace(" ", ""))) for c in cells)


def _proportional_x_weights(avg_lens: list[float], x_indices: list[int]) -> list[float]:
    """Allocate balanced proportional column weights clamped in [0.75, 1.85]."""
    n_x = len(x_indices)
    if n_x <= 1:
        return [1.0] * n_x
    raw = [max(avg_lens[i], 14.0) ** 0.45 for i in x_indices]
    weights = [n_x * r / sum(raw) for r in raw]
    for _ in range(5):
        clamped = [min(1.85, max(0.75, w)) for w in weights]
        scale = n_x / sum(clamped)
        weights = [w * scale for w in clamped]
    return weights


def _render_table(
    rows: list[list[str]], align_line: str, caption: str | None, *, lang: str = "vi"
) -> str:
    align_cells = _split_table_row(align_line)
    ncols = len(rows[0]) if rows else len(align_cells)
    raw_aligns: list[str] = []
    for i in range(ncols):
        c = align_cells[i].strip() if i < len(align_cells) else ""
        if c.endswith(":") and not c.startswith(":"):
            raw_aligns.append("r")
        elif c.startswith(":") and c.endswith(":"):
            raw_aligns.append("c")
        else:
            raw_aligns.append("l")

    col_lens = [0] * ncols
    col_sums = [0] * ncols
    nrows = max(1, len(rows))
    for r in rows:
        for i in range(ncols):
            val = r[i] if i < len(r) else ""
            vlen = len(re.sub(r"[`*]", "", val))
            col_lens[i] = max(col_lens[i], vlen)
            col_sums[i] += vlen
    avg_lens = [s / nrows for s in col_sums]

    hdr_chars = sum(len(re.sub(r"[`*]", "", h)) for h in (rows[0] if rows else []))
    total_chars = sum(col_lens)
    allow_tabularx = ncols <= 5 or (ncols == 6 and hdr_chars <= 75 and total_chars <= 105)

    x_indices: list[int] = []
    if allow_tabularx:
        for i in range(ncols):
            if raw_aligns[i] == "l" and ((col_lens[i] > 20) or (ncols <= 4 and col_lens[i] > 16)):
                x_indices.append(i)
        if not x_indices and ncols <= 4 and total_chars > 65:
            x_indices.append(col_lens.index(max(col_lens)))

    has_x = bool(x_indices)
    x_weights = _proportional_x_weights(avg_lens, x_indices)
    x_weight_map = dict(zip(x_indices, x_weights, strict=True))

    font_cmd = r"\scriptsize" if ncols >= 7 else r"\footnotesize"
    tabcolsep_pt = 3.5 if ncols >= 7 else 4.5
    tabcolsep_cmd = f"\\setlength{{\\tabcolsep}}{{{tabcolsep_pt}pt}}"
    clean_cap = (
        re.sub(r"^\*\*(?:Bảng|Table)\s+[\d.]+:\*\*\s*", "", caption.strip()) if caption else ""
    )

    use_longtable = len(rows) >= 8 and has_x and total_chars > 130
    if use_longtable:
        avail_cm = 15.6 - (ncols - 1) * (2.0 * tabcolsep_pt * 2.54 / 72.27)
        fixed_cm: dict[int, float] = {}
        for i in range(ncols):
            if i not in x_weight_map:
                fixed_cm[i] = max(0.90, 0.28 + col_lens[i] * 0.165)
        rem_cm = max(4.0, avail_cm - sum(fixed_cm.values()))
        exact_specs: list[str] = []
        for i in range(ncols):
            if i in x_weight_map:
                pw = rem_cm * (x_weight_map[i] / len(x_indices))
                exact_specs.append(f">{{\\raggedright\\arraybackslash}}p{{{pw:.2f}cm}}")
            else:
                exact_specs.append(raw_aligns[i])
        lt_spec_str = "@{}" + "".join(exact_specs) + "@{}"
        cont_lbl = "tiếp theo" if lang == "vi" else "continued"
        lines = [
            "{",
            f"  {font_cmd}",
            f"  {tabcolsep_cmd}",
            f"  \\begin{{longtable}}{{{lt_spec_str}}}",
        ]
        if clean_cap:
            cap_tex = _format_inline(clean_cap)
            lines.append(f"    \\caption{{{cap_tex}}} \\\\")
        lines.append(r"    \toprule")
        if rows:
            lines.append(r"    \rowcolor{hdrbg}")
            hdr = " & ".join(f"\\textbf{{{_format_inline(c)}}}" for c in rows[0])
            lines.append(f"    {hdr} \\\\")
        lines.extend([r"    \midrule", r"    \endfirsthead"])
        if clean_cap:
            lines.append(f"    \\caption[]{{{_format_inline(clean_cap)} ({cont_lbl})}} \\\\")
        lines.append(r"    \toprule")
        if rows:
            lines.append(r"    \rowcolor{hdrbg}")
            hdr = " & ".join(f"\\textbf{{{_format_inline(c)}}}" for c in rows[0])
            lines.append(f"    {hdr} \\\\")
        lines.extend(
            [
                r"    \midrule",
                r"    \endhead",
                r"    \bottomrule",
                r"    \endfoot",
            ]
        )
        for row in rows[1:]:
            padded = [row[i] if i < len(row) else "" for i in range(ncols)]
            body = " & ".join(_format_inline(c) for c in padded)
            lines.append(f"    {body} \\\\")
        lines.extend([r"  \end{longtable}", "}", ""])
        return "\n".join(lines)

    specs: list[str] = []
    for i in range(ncols):
        if i in x_weight_map:
            w = x_weight_map[i]
            if abs(w - 1.0) < 0.03:
                specs.append(r">{\raggedright\arraybackslash}X")
            else:
                specs.append(f">{{\\hsize={w:.3f}\\hsize\\raggedright\\arraybackslash}}X")
        else:
            specs.append(raw_aligns[i])

    spec_str = "".join(specs)
    lines = [
        r"\begin{table}[!htbp]",
        r"  \centering",
        f"  {font_cmd}",
        f"  {tabcolsep_cmd}",
    ]
    if clean_cap:
        lines.append(f"  \\caption{{{_format_inline(clean_cap)}}}")

    needs_resize = not has_x and (ncols >= 6 or total_chars > 75 or hdr_chars > 65)
    if has_x:
        lines.append(f"  \\begin{{tabularx}}{{\\textwidth}}{{{spec_str}}}")
    elif needs_resize:
        lines.append(r"  \resizebox{\textwidth}{!}{%")
        lines.append(f"  \\begin{{tabular}}{{{spec_str}}}")
    else:
        lines.append(f"  \\begin{{tabular}}{{{spec_str}}}")

    lines.append(r"    \toprule")
    if rows:
        lines.append(r"    \rowcolor{hdrbg}")
        hdr = " & ".join(f"\\textbf{{{_format_inline(c)}}}" for c in rows[0])
        lines.append(f"    {hdr} \\\\")
        lines.append(r"    \midrule")
    for row in rows[1:]:
        padded = [row[i] if i < len(row) else "" for i in range(ncols)]
        body = " & ".join(_format_inline(c) for c in padded)
        lines.append(f"    {body} \\\\")

    lines.append(r"    \bottomrule")
    if has_x:
        lines.append(r"  \end{tabularx}")
    elif needs_resize:
        lines.append(r"  \end{tabular}%")
        lines.append(r"  }")
    else:
        lines.append(r"  \end{tabular}")
    lines.extend([r"\end{table}", ""])
    return "\n".join(lines)


def _render_code_block(block_lines: list[str]) -> str:
    """Render UTF-8 code/directory blocks cleanly without listings byte-corrupting Vietnamese."""
    sanitized = _sanitize_listing_code("\n".join(block_lines))
    rendered_lines: list[str] = []
    for raw_ln in sanitized.splitlines():
        lead = len(raw_ln) - len(raw_ln.lstrip(" "))
        prefix = r"\ " * lead
        body = _escape_plain(raw_ln.lstrip(" ")).replace("~", r"\textasciitilde{}")
        line_tex = f"{prefix}{body}" if body else r"\strut"
        rendered_lines.append(line_tex)
    inner = "\\\\\\relax\n".join(rendered_lines)
    return (
        r"\par\smallskip\noindent" + "\n"
        r"\fcolorbox{navyaccent!40}{boxbg}{%" + "\n"
        r"\begin{minipage}{\dimexpr\textwidth-16pt\relax}" + "\n"
        r"\ttfamily\footnotesize\raggedright\setlength{\parindent}{0pt}" + "\n" + inner + "\n"
        r"\end{minipage}%" + "\n"
        r"}\par\smallskip"
    )


def _sanitize_listing_code(code: str) -> str:
    box_map = {
        "\u250c": "+",
        "\u2510": "+",
        "\u2514": "+",
        "\u2518": "+",
        "\u251c": "+",
        "\u2524": "+",
        "\u252c": "+",
        "\u2534": "+",
        "\u253c": "+",
        "\u2500": "-",
        "\u2502": "|",
        "\u25bc": "v",
        "\u25b2": "^",
        "\u25ba": ">",
        "\u25c4": "<",
        "\u2192": "->",
        "\u2190": "<-",
        "\u2265": ">=",
        "\u2264": "<=",
    }
    out = code
    for old, new in box_map.items():
        out = out.replace(old, new)
    return out


def convert_markdown_chapter(md_text: str, *, lang: str, chapter_num: int) -> str:
    """Convert one Markdown thesis chapter into publication-grade LaTeX body text."""
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    in_ul = False
    in_ol = False
    pending_caption: str | None = None
    mermaid_idx = 0

    def close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append(r"\end{itemize}")
            in_ul = False
        if in_ol:
            out.append(r"\end{enumerate}")
            in_ol = False

    def flush_pending_caption() -> None:
        nonlocal pending_caption
        if pending_caption is not None:
            out.append(_format_inline(pending_caption))
            out.append("")
            pending_caption = None

    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()

        if stripped.startswith("```"):
            flush_pending_caption()
            close_lists()
            code_lang = stripped[3:].strip()
            block_lines: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block_lines.append(lines[i])
                i += 1
            i += 1
            if code_lang == "mermaid":
                if chapter_num == 3:
                    out.append(_tikz_ch3_pipeline(lang))
                else:
                    mermaid_idx += 1
                    out.append(_tikz_diagram(mermaid_idx, lang))
            else:
                out.append(_render_code_block(block_lines))
            out.append("")
            continue

        if not stripped:
            close_lists()
            out.append("")
            i += 1
            continue

        if re.fullmatch(r"-{3,}", stripped):
            flush_pending_caption()
            close_lists()
            out.append(r"\medskip")
            i += 1
            continue

        if re.match(r"^\*\*(?:Hình|Figure)\s+[\d.]+:\*\*", stripped):
            close_lists()
            i += 1
            stop_prefixes = ("#", "```", "|", ">", "-", "---")
            while (
                i < len(lines)
                and lines[i].strip()
                and not lines[i].strip().startswith(stop_prefixes)
            ):
                i += 1
            continue

        if re.match(r"^\*\*(?:Bảng|Table)\s+[\d.]+:\*\*", stripped):
            close_lists()
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and lines[j].strip().startswith("|"):
                pending_caption = stripped
                i += 1
                continue

        if stripped.startswith("|") and i + 1 < len(lines) and _is_table_sep(lines[i + 1]):
            close_lists()
            cap = pending_caption
            pending_caption = None
            t_rows: list[list[str]] = [_split_table_row(raw)]
            align_line = lines[i + 1]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                t_rows.append(_split_table_row(lines[i]))
                i += 1
            out.append(_render_table(t_rows, align_line, cap, lang=lang))
            if chapter_num == 5 and cap:
                cap_num = re.search(r"(?:Bảng|Table)\s+(5\.\d+):", cap)
                fig_by_table = {
                    "5.4": _pgfplots_pareto,
                    "5.7": _pgfplots_sensitivity,
                    "5.12": _pgfplots_v2_speed_cost_pareto,
                    "5.13": _pgfplots_v2_timing_breakdown,
                    "5.14": _pgfplots_v2_ablation_speedup,
                }
                if cap_num and cap_num.group(1) in fig_by_table:
                    out.append(fig_by_table[cap_num.group(1)](lang))
            continue

        flush_pending_caption()

        if stripped.startswith("# "):
            close_lists()
            title = re.sub(r"^(?:Chương|Chapter)\s+\d+\s*:\s*", "", stripped[2:].strip())
            out.append(f"\\chapter{{{_format_inline(title)}}}")
            i += 1
            continue
        if stripped.startswith("## "):
            close_lists()
            out.append(r"\FloatBarrier")
            out.append(r"\Needspace{5\baselineskip}")
            raw_title = re.sub(r"^\d+\.\d+\.\s*", "", stripped[3:].strip())
            out.append(f"\\section{{{_format_inline(raw_title)}}}")
            i += 1
            continue
        if stripped.startswith("### "):
            close_lists()
            out.append(r"\Needspace{4\baselineskip}")
            raw_title = re.sub(r"^\d+\.\d+\.\d+\.\s*", "", stripped[4:].strip())
            out.append(f"\\subsection{{{_format_inline(raw_title)}}}")
            i += 1
            continue
        if stripped.startswith("#### "):
            close_lists()
            title = _format_inline(stripped[5:].strip())
            out.append(f"\\paragraph{{{title}}}")
            i += 1
            continue

        if stripped.startswith("$$"):
            close_lists()
            if stripped.endswith("$$") and len(stripped) > 4:
                out.append(stripped)
                i += 1
                continue
            math_lines = [stripped]
            i += 1
            while i < len(lines) and "$$" not in lines[i]:
                math_lines.append(lines[i])
                i += 1
            if i < len(lines):
                math_lines.append(lines[i])
                i += 1
            out.append("\n".join(math_lines))
            continue

        if stripped.startswith(">"):
            close_lists()
            quote_text = stripped.lstrip(">").strip()
            out.append(f"\\begin{{thesisquote}}{_format_inline(quote_text)}\\end{{thesisquote}}")
            i += 1
            continue

        ul_match = re.match(r"^[-*]\s+(.*)$", stripped)
        if ul_match:
            if in_ol:
                out.append(r"\end{enumerate}")
                in_ol = False
            if not in_ul:
                out.append(r"\begin{itemize}")
                in_ul = True
            out.append(f"  \\item {_format_inline(ul_match.group(1))}")
            i += 1
            continue

        ol_match = re.match(r"^\d+\.\s+(.*)$", stripped)
        if ol_match:
            if in_ul:
                out.append(r"\end{itemize}")
                in_ul = False
            if not in_ol:
                out.append(r"\begin{enumerate}")
                in_ol = True
            out.append(f"  \\item {_format_inline(ol_match.group(1))}")
            i += 1
            continue

        close_lists()
        out.append(_format_inline(stripped))
        i += 1

    flush_pending_caption()
    close_lists()
    return "\n".join(out)


def build_thesis_tex(*, lang: str = "vi") -> Path:
    """Generate either thesis/de_an_thac_si.tex (vi) or thesis/masters_thesis_en.tex (en)."""
    files = CHAPTER_FILES_VI if lang == "vi" else CHAPTER_FILES_EN
    out_name = "de_an_thac_si.tex" if lang == "vi" else "masters_thesis_en.tex"
    sections: list[str] = [_preamble(lang)]
    for ch_idx, fname in enumerate(files, start=1):
        ch_path = THESIS_DIR / fname
        md_text = ch_path.read_text(encoding="utf-8")
        sections.append(f"\n% === {fname} ===\n")
        sections.append(convert_markdown_chapter(md_text, lang=lang, chapter_num=ch_idx))
    sections.append(EPILOGUE)
    out_path = THESIS_DIR / out_name
    out_path.write_text("\n".join(sections), encoding="utf-8")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build VI/EN Master's thesis TeX files.")
    parser.add_argument("--lang", choices=["vi", "en", "both"], default="vi")
    args = parser.parse_args()
    langs = ["vi", "en"] if args.lang == "both" else [args.lang]
    for lang in langs:
        tex_path = build_thesis_tex(lang=lang)
        print(f"[thesis] Wrote {tex_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
