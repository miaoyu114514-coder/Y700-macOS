#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Offline regression fixture. Only the test inputs use Y700 geometry.
set -euo pipefail
repo="$(cd "$(dirname "$0")"/../.. && pwd)"
up="${Y700_UPSTREAM:-$repo/inputs/upstream-v015}"
rev=c5dee36fa8637bc6b558168fc0609f5ae8750547
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
git -c safe.directory="$up" -C "$up" archive "$rev" drivers/soc/display/Sm8750Dpu drivers/common/include/SurfacePixels.h drivers/soc/display/dpu/board-header.py boards/erhai/board.toml boards/erhai/gop.toml | tar -xf -
mkdir y7 er
d=drivers/soc/display/Sm8750Dpu
python3 drivers/soc/display/dpu/board-header.py "$repo/y700-macos/boards/erhai/board.toml" y7/ErhaiDpuBoard.h
python3 drivers/soc/display/dpu/board-header.py boards/erhai/board.toml er/ErhaiDpuBoard.h
c++ -std=c++20 -O2 -Wall -Wextra -Werror -I er -I "$d" "$d/tests/dpu_flip_host.cpp" -o er/upstream
./er/upstream
c++ -std=c++20 -Wall -Wextra -Werror -I y7 -I "$d" -DHOST_TEST "$repo/y700_display/board.cpp" -o y7/board
./y7/board
python3 - "$repo/y700_display/board.cpp" <<'PY'
from pathlib import Path
t=Path('drivers/soc/display/Sm8750Dpu/tests/dpu_flip_host.cpp').read_text()
t=t[:t.index('// ----------------------------------------------------------------------------------------------------------------- tests')]
a=t.index('static void bootState')
b=t.index('\n}',a)
sub=t[a:b].replace('2400u << 16 | 1696','3040u << 16 | 952').replace('v && variant == 0 ? 1696 : 0);','v && variant == 0 ? 952 : 0);\n      set(b + kOutXy, v*952);').replace('6784 : 0','3808 : 0').replace('lmStage(0) + kLmFgSrcSel, 0xc040);','lmStage(5) + kLmFgSrcSel, 0x4140);').replace('lmStage(0) + kLmFgSrcSel, 0xc041);','lmStage(5) + kLmFgSrcSel, 0x4140);')
t=t[:a]+sub+t[b:]
t=t.replace('2400ull * 13568','3040ull * 7616').replace('r.width = 3392;', 'r.width = 1904;').replace('r.height = 2400;', 'r.height = 3040;')
Path('sim.cpp').write_text(t)
import sys
board=Path(sys.argv[1]).read_text()
Path('board_check.h').write_text(board[:board.index('#ifndef HOST_TEST')])
PY
cat >>sim.cpp <<'CPP'
#include "SurfacePixels.h"
#define HOST_TEST
#include "board_check.h"
int main() {
  Rig r;
  CHECK(supported(r.s));
  r.hw.attachIrq();
  const bool up=r.ready();
  printf("board=%d ready=%d ubwc=%d pipes=%u\n", supported(r.s),up,r.f.ubwcReady,r.f.path.count);
  if(!up || !r.f.ubwcReady) return 1;
  CHECK(r.f.path.count==2);
  constexpr auto pixels=surfacePixels({0,1904,3040,7680,4,1,SurfaceCompressionAgx,1,32<<20});
  constexpr auto uncompressed=surfacePixels({0,1904,3040,7680,4,1,SurfaceCompressionAgx,1,7680*3040});
  CHECK(uncompressed.flagsBytes==0 && uncompressed.bytesPerRow==7680);
  CHECK(pixels.flagsBytes==98304 && pixels.flagsBytesPerRow==128 && pixels.bytesPerRow==7680);
  constexpr uint64_t bytes=pixels.flagsBytes+pixels.bytesPerRow*3040;
  printf("rows=%llu metadata=%llu combined=%llu\n",(unsigned long long)pixels.bytesPerRow,(unsigned long long)pixels.flagsBytes,(unsigned long long)bytes);
  FakeSurface tiles(0x900000000ull,bytes),rows(0x910000000ull,7680ull*3040);
  for(unsigned i=0;i<32;++i){
    bool c=i%2==0;
    auto q=req(c?&tiles:&rows,7680);
    if(c){q.flagsBytes=pixels.flagsBytes;q.flagsRowBytes=pixels.flagsBytesPerRow;}
    CHECK(checkSurface(q).result==kSm8750DpuFlipShown);
    auto result=r.f.request(q);
    CHECK(result==kSm8750DpuFlipShown && q.latched);
    if(failures){printf("iter=%u result=%d\n",i,int(result));return 1;}
    for (unsigned j=0;j<2;++j){
      const uint64_t b=kMdp+kPipes[j].base;
      CHECK(r.dpu.rd(b+kSrcXy)==952*j && r.dpu.rd(b+kOutXy)==952*j);
      CHECK(r.dpu.rd(b+kYStride0)==7680 && r.dpu.rd(b+kYStride1)==(c?128:0));
      CHECK((r.dpu.rd(b+kOpMode)&1)==c);
      CHECK(r.dpu.rd(b+kSrc0Addr)==sm::slotIova(unsigned(r.f.slots.shown))+(c?98304:0));
    }
  }
  auto restore=req(nullptr);
  CHECK(r.f.request(restore)==kSm8750DpuFlipShown);
  CHECK(r.dpu.rd(kMdp+kPipes[1].base+kYStride0)==7616);
  CHECK(r.f.st.decodeErrors==0);
  printf("%s 32 alternating scanout requests and restore, failures=%d\n",failures?"FAIL":"PASS",failures);
  return failures?1:0;
}
CPP
c++ -std=c++20 -O1 -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=undefined -I y7 -I "$d" -I "$d/tests" -I drivers/common/include -I "$repo/y700_display" sim.cpp -o sim && ./sim
