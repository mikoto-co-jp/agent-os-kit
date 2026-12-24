#!/bin/sh
# 最後の門: 箱（08プロジェクト）と受付（00朝廷）の正本を会社の表へ移した本陣だけ、保存の前に表へ書く。書けなければ保存を止める。
# 🔑 ほかの門が全部通った後に撃つ（秘密の門で落ちた紙を表へ出さない）＝順番は pre-commit が持つ。
# 印の紙も手元の控えも無い本陣と、中の OS の保存では、何も撃たずに通る。
D=$(cd "$(dirname "$0")" && pwd)
TOP=$(git rev-parse --show-toplevel) || exit 0
COMMON=$(git rev-parse --git-common-dir) || exit 0
[ -e "$TOP/08プロジェクト/.本文は社の表.json" ] || [ -e "$COMMON/honjin-boxes.json" ] || exit 0
exec python3 "$D/../honjin_boxes.py" gate "$TOP"
