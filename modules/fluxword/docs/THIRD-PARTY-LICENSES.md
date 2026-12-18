# FluxWord 词库来源

## 构词资料（2026-12-04 新增）

MorphyNet · Khuyagbaatar Batsuren, Gábor Bella, Fausto Giunchiglia，来源 https://github.com/kbatsuren/MorphyNet ，固定提交 `f6cecb96a8bda785542f1c620462f0f4ca45ba86`。派生关系子集经筛选、拼写校验、组合后使用；本次中文词缀含义、少量经典词根和词源助记为 FluxWord 原创教学整理，未声称是来源原文。上述派生及原创注解作为独立资料集按 CC BY-SA 3.0 提供，许可 https://creativecommons.org/licenses/by-sa/3.0/ ，源数据与修改脚本随 013 SQL、`enrich_fluxword_morphology.py`、`fluxword_morphology_catalog.py` 发布。中文独立词基释义保留 KyleBing 的 BSD-3-Clause 来源与许可，见下文。客户端按分析及成分分别显示署名、来源和许可；不将数据许可自动扩展到应用代码。更完整的范围与整理方法见 `fluxword-morphology.md`。

KyleBing/english-vocabulary

固定提交：731240a848dca14e2cf17510f384312b788863c1

BSD 3-Clause License

Copyright (c) 2022-2026, KyleBing

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.


## ECDICT 音标

来源：https://github.com/skywind3000/ECDICT

固定提交：39cfb9672c0906b63569e0453c2e6abfb9ab182a

MIT License

Copyright (c) 2025 Linwei

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.


## Tatoeba 英文例句

首批英文例句使用官方单独提供的 CC0 1.0 导出；后续双语例句使用下述独立署名的 CC BY 语料。

来源：https://downloads.tatoeba.org/exports/per_language/eng/eng_sentences_CC0.tsv.bz2

许可：https://creativecommons.org/publicdomain/zero/1.0/

快照 SHA256：c2e2edd063a31cbbc8e416a4858225e934bbb0afff485031821e59f230ccf1ca

每个保留句子附 Tatoeba 编号及原句链接。来源版本和文件摘要保存于 `fluxword_dictionary_sources`；导入程序只补全缺失公共字段。

## Tatoeba 中英例句和译文

许可：Creative Commons Attribution 2.0 France（CC BY 2.0 FR）

许可全文：https://creativecommons.org/licenses/by/2.0/fr/

使用官方 `eng_sentences_detailed.tsv.bz2`、`cmn_sentences_detailed.tsv.bz2` 及 `cmn-eng_links.tsv.bz2`。每一对均保留英文作者、中文作者、各自句子编号、原句链接及许可；页面展示两条署名，原句和译文未改写。出处也在 011 SQL、数据库和导入报告保存。语料更新需重新审核，正常学习不会实时请求 Tatoeba。
