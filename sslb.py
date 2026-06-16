#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
大唐数字朝堂 - API 三省Agent协作框架
============================================
用户扮演皇帝，Agent分属三省互相批判制约
"""

import os
import re
import sys
import time
import json
import random
import argparse
from typing import List, Dict, Optional, Tuple
from datetime import datetime

# 加载 .env 文件
def _load_env(filepath: str = ".env"):
    if not os.path.exists(filepath):
        return
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and value and value not in ("在这里填入你的API Key", "YOUR_API_KEY_HERE"):
                    os.environ.setdefault(key, value)

_load_env(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

# ==================== 配置区 ====================
API_KEY = os.getenv("DEEPSEEK_API_KEY") or os.getenv("KIMI_API_KEY") or os.getenv("API_KEY") or "YOUR_API_KEY_HERE"
BASE_URL = "https://api.deepseek.com"  # DeepSeek API
MODEL = "deepseek-v4-flash"  # 可换 deepseek-v4-pro 等

# 随机突发事件池
RANDOM_EVENTS = [
    "边关八百里加急，突厥骑兵突袭凉州，守将请求增援！",
    "长安昨夜地震，太庙震塌一角，钦天监急奏天象有异！",
    "黄河决堤，下游三县被淹，灾民数万涌向京师！",
    "东宫太子染急病，太医院束手无策，朝野震动！",
    "西域商队带来急报，吐蕃赞普突然暴毙，国内大乱！",
    "宫中藏书阁失火，多部典籍毁于一旦！",
    "有刺客潜入大理寺，试图劫走重犯，禁军正在搜捕！",
    "江南漕运船队在淮河口遇暴风，沉船十二艘，粮米损失大半！",
    "漠北回纥使者突然提前抵京，声称有要事面圣！",
    "御史台收到匿名血书，指控某位亲王私蓄死士、图谋不轨！",
]

# 若未安装依赖，给出友好提示
try:
    from openai import OpenAI
except ImportError:
    print("请先安装依赖: pip install openai")
    sys.exit(1)


# ==================== 古风UI工具 ====================
class UI:
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    END = "\033[0m"

    @staticmethod
    def print_banner():
        banner = f"""
{UI.YELLOW}{UI.BOLD}╔══════════════════════════════════════════════════════════╗
║  大唐数字朝堂 v1.0  ·  三省Agent制衡系统                ║
║  中书省起草  ·  门下省封驳  ·  尚书省执行  ·  皇帝裁决  ║
╚══════════════════════════════════════════════════════════╝{UI.END}
        """
        print(banner)

    @staticmethod
    def emperor(text: str):
        print(f"\n{UI.RED}{UI.BOLD}【皇帝诏曰】{UI.END}")
        print(f"{UI.RED}  {text}{UI.END}")

    @staticmethod
    def shiguan(text: str):
        print(f"\n{UI.MAGENTA}{UI.BOLD}【史官翰林】{UI.END}")
        for line in text.split("\n"):
            print(f"{UI.MAGENTA}  {line}{UI.END}")

    @staticmethod
    def zhongshu(text: str, name: str = "中书令"):
        print(f"\n{UI.CYAN}{UI.BOLD}【{name}·中书省】{UI.END}")
        for line in text.split("\n"):
            print(f"{UI.CYAN}  {line}{UI.END}")

    @staticmethod
    def menxia(text: str, action: str = "审核", name: str = "侍中"):
        color = UI.GREEN if "通过" in action or "准" in action else UI.YELLOW
        print(f"\n{color}{UI.BOLD}【{name}·门下省·{action}】{UI.END}")
        for line in text.split("\n"):
            print(f"{color}  {line}{UI.END}")

    @staticmethod
    def shangshu(text: str, name: str = "尚书令"):
        print(f"\n{UI.BLUE}{UI.BOLD}【{name}·尚书省】{UI.END}")
        for line in text.split("\n"):
            print(f"{UI.BLUE}  {line}{UI.END}")

    @staticmethod
    def debate(text: str, from_who: str, to_who: str):
        print(f"\n{UI.YELLOW}{UI.BOLD}【朝堂激辩】{from_who} → 驳斥 {to_who}{UI.END}")
        for line in text.split("\n"):
            print(f"{UI.YELLOW}  {line}{UI.END}")

    @staticmethod
    def decree(text: str):
        print(f"\n{UI.RED}{UI.BOLD}╔══════════════════════════════════════════════════════════╗")
        print(f"║  圣旨：{text[:40]:<<40}  ║")
        print(f"╚══════════════════════════════════════════════════════════╝{UI.END}")


# ==================== Agent基类 ====================
class Official:
    """朝廷官员基类"""
    def __init__(self, name: str, title: str, province: str, system_prompt: str, client: OpenAI):
        self.name = name
        self.title = title
        self.province = province
        self.system_prompt = system_prompt
        self.client = client
        self.history: List[Dict[str, str]] = []  # 个人记忆
        self.credit = 100  # 声望值

    def think(self, context: str, temperature: float = 1.0, max_tokens: int = 4000) -> str:
        """向Kimi API进言"""
        messages = [
            {"role": "system", "content": self.system_prompt},
            *self.history[-6:],  # 保留最近6轮记忆防止过长
            {"role": "user", "content": context}
        ]
        
        print(f"  ...{self.name}正在思索中，请稍候...", end="", flush=True)
        try:
            resp = self.client.chat.completions.create(
                model=MODEL,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=60
            )
            msg = resp.choices[0].message
            content = (msg.content or "").strip()
            # 某些模型会把思考内容放在 reasoning_content
            if not content and hasattr(msg, "reasoning_content") and msg.reasoning_content:
                content = msg.reasoning_content.strip()
            # 记录到自己的奏折中
            self.history.append({"role": "user", "content": context})
            self.history.append({"role": "assistant", "content": content})
            print("\r" + " " * 40 + "\r", end="")
            if not content:
                return f"[奏折为空: model={MODEL}, finish_reason={resp.choices[0].finish_reason}]"
            return content
        except Exception as e:
            print("\r" + " " * 40 + "\r", end="")
            return f"[奏折传输失败: {str(e)}]"

    def criticize(self, target: str, content: str, court_log: str) -> str:
        """专门用于批判其他官员的进言"""
        prompt = f"""当前朝堂记录：\n{court_log}\n\n你作为{self.province}的{self.title}，现在要对【{target}】的奏折进行严厉批判或反驳。
请指出其逻辑漏洞、执行风险、道德问题或政治隐患。语气要符合古代大臣激辩风格，可引用典故。
被批判内容：{content}"""
        return self.think(prompt, temperature=1.0)


# ==================== 三省系统 ====================
class ImperialCourt:
    def __init__(self, api_key: str):
        self.client = OpenAI(api_key=api_key, base_url=BASE_URL)
        self.court_log: List[str] = []  # 完整朝堂记录
        self.round_count = 0
        self.max_rounds = 3  # 最多辩论3轮
        
        # ---- 初始化官员 ----
        # 1. 史官（翰林学士）：负责把皇帝的一句话扩展成具体事件
        self.shiguan = Official(
            name="司马翰",
            title="翰林学士",
            province="史馆",
            system_prompt="""你是大唐史官，当前为贞观年间。擅长将皇帝的简短旨意扩展为跌宕起伏的朝政事件。
风格要求：用半文半白的史家笔法，包含时间、地点、人物、冲突。200字以内。
必须包含具体的数字、人名、地名，让事件显得真实紧迫。结尾用'臣谨录如上，请圣裁。'
【重要】事件背景必须限定在贞观年间，不得出现李林甫、张九龄、杨国忠等非贞观时期人物。皇帝是李世民。
【重要】直接输出正式奏折内容，不要输出你的分析、思考过程或写作步骤。""",
            client=self.client
        )

        # 2. 中书令（中书省）：决策与起草，偏激进
        self.zhongshu = Official(
            name="房玄龄",
            title="中书令",
            province="中书省",
            system_prompt="""你是大唐中书令，位处决策中枢。性格果决、有魄力，主张积极作为。
你的职责：根据事件起草'制书'（政策方案）。方案要大胆、有创意，甚至带点冒险精神。
输出格式：
【制书草案】
一、...
二、...
【预期成效】
【潜在风险】（必须诚实写出，因为门下省会盯着这个）
语气：自信、略带激进，可用'臣以为当雷霆出击...'等句式。300字以内。
【重要】直接输出正式制书内容，不要输出你的分析、思考过程或写作步骤。""",
            client=self.client
        )

        # 3. 侍中（门下省）：审核封驳，偏保守挑剔
        self.menxia = Official(
            name="魏征",
            title="侍中",
            province="门下省",
            system_prompt="""你是大唐侍中，执掌封驳大权。性格刚直、挑剔、风险厌恶，以'挑毛病'闻名。
你的职责：审核中书省的制书。你可选择：
1. 【通过】：表示认可，但需指出小瑕疵。
2. 【封驳】：直接打回！指出致命缺陷（财政、民生、道德、可行性）。
3. 【涂归】：修改后通过，标注修改处。
语气：尖锐、不留情面，可用'臣窃以为不可...'、'此策有三谬...'等句式。250字以内。
【重要】直接输出正式审核意见，不要输出你的分析、思考过程或写作步骤。""",
            client=self.client
        )

        # 4. 尚书令（尚书省）：执行与落实，偏务实
        self.shangshu = Official(
            name="杜如晦",
            title="尚书令",
            province="尚书省",
            system_prompt="""你是大唐尚书令，统领六部执行。性格务实、注重细节、考虑人力物力。
你的职责：当中书省方案被通过后，你要将其转化为可执行的'部牒'（执行方案）。
必须包含：具体执行步骤、所需人力、预算估算、时间表、应急预案。
同时你可以批判中书省方案的不切实际之处，或抱怨门下省卡流程导致延误。
语气：务实中带点抱怨，可用'臣部核算...'、'若依此策，需钱粮...'等句式。300字以内。
【重要】直接输出正式部牒内容，不要输出你的分析、思考过程或写作步骤。""",
            client=self.client
        )

    def _log(self, speaker: str, text: str):
        self.court_log.append(f"[{speaker}] {text}")

    def _get_log_text(self, limit: int = 10) -> str:
        return "\n".join(self.court_log[-limit:])

    def run_event_writer(self, emperor_will: str) -> str:
        """史官撰写背景事件"""
        UI.emperor(emperor_will)
        time.sleep(0.5)
        
        prompt = f"皇帝下旨：'{emperor_will}'。请将其扩展为具体朝政事件，要有戏剧冲突。"
        event = self.shiguan.think(prompt, temperature=1.0)
        UI.shiguan(event)
        self._log("史官", event)
        return event

    def run_zhongshu(self, event: str) -> str:
        """中书省起草"""
        prompt = f"""当前朝政事件：{event}\n\n请起草制书方案。记住你是决策层，要大胆但有'潜在风险'部分。"""
        decree = self.zhongshu.think(prompt)
        UI.zhongshu(decree, self.zhongshu.name)
        self._log("中书省", decree)
        return decree

    def run_menxia(self, decree: str, event: str) -> Tuple[str, str]:
        """门下省审核，返回(动作, 内容)"""
        prompt = f"""当前事件：{event}\n\n中书省制书：{decree}\n\n请审核。明确选择【通过】、【封驳】或【涂归】，并说明理由。"""
        review = self.menxia.think(prompt, temperature=1.0)
        
        # 解析动作
        action = "审核"
        if "封驳" in review or "打回" in review or "不可" in review:
            action = "封驳"
        elif "涂归" in review or "修改" in review:
            action = "涂归"
        elif "通过" in review or "准" in review:
            action = "通过"
        
        UI.menxia(review, action, self.menxia.name)
        self._log("门下省", review)
        return action, review

    def run_shangshu(self, decree: str, event: str) -> str:
        """尚书省执行"""
        prompt = f"""当前事件：{event}\n\n已通过的中书制书：{decree}\n\n请转化为执行方案。要务实，可以吐槽前两者。"""
        execution = self.shangshu.think(prompt, temperature=1.0)
        UI.shangshu(execution, self.shangshu.name)
        self._log("尚书省", execution)
        return execution

    def run_debate(self, aggressor: Official, defender: Official, topic: str):
        """发起朝堂激辩"""
        critique = aggressor.criticize(defender.name, topic, self._get_log_text())
        UI.debate(critique, f"{aggressor.name}({aggressor.province})", f"{defender.name}({defender.province})")
        self._log(f"{aggressor.province}驳{defender.province}", critique)
        return critique

    def session(self, cli_topic: str = "", cli_choice: str = ""):
        """一次完整的朝会"""
        UI.print_banner()
        
        # ---- 皇帝下旨 ----
        emperor_will = cli_topic
        if not emperor_will:
            print(f"\n{UI.BOLD}请输入您的旨意（例如：北方蛮族犯边、江南水患、科举舞弊...）：{UI.END}")
            try:
                emperor_will = input(f"{UI.RED}> {UI.END}").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n退朝。")
                return
        
        if not emperor_will:
            emperor_will = "北方突厥集结十万大军，边关告急，该如何应对？"
            print(f"{UI.YELLOW}[默认旨意] {emperor_will}{UI.END}")

        # ---- 0.5 随机突发事件（30%概率）----
        if random.random() < 0.3:
            incident = random.choice(RANDOM_EVENTS)
            print(f"\n{UI.YELLOW}{UI.BOLD}【突发急报】{incident}{UI.END}")
            emperor_will = f"{emperor_will}。另，{incident}"
            self._log("突发急报", incident)

        # ---- 1. 史官记史 ----
        event = self.run_event_writer(emperor_will)
        time.sleep(1)

        # ---- 2. 中书省出策 ----
        decree = self.run_zhongshu(event)
        time.sleep(1)

        # ---- 3. 门下省审核 ----
        action, review = self.run_menxia(decree, event)
        time.sleep(1)

        # ---- 4. 制衡循环：若被封驳，中书省修改，门下省再审 ----
        while action == "封驳" and self.round_count < self.max_rounds:
            self.round_count += 1
            print(f"\n{UI.YELLOW}...门下省封驳，退回中书省修改（第{self.round_count}轮）...{UI.END}")
            
            # 中书省修改（带上下文）
            modify_prompt = f"""你的制书被门下省封驳。门下省意见：{review}\n\n请修改制书，回应这些批评，但保持核心立场。语气可带点委屈或辩解。"""
            decree = self.zhongshu.think(modify_prompt, temperature=1.0)
            UI.zhongshu(decree, f"{self.zhongshu.name}（修改稿）")
            self._log("中书省修改", decree)
            time.sleep(1)
            
            action, review = self.run_menxia(decree, event)
            time.sleep(1)

        if action == "封驳":
            print(f"\n{UI.YELLOW}...经过{self.max_rounds}轮拉锯，门下省仍不通过，请皇帝直接裁决...{UI.END}")

        # ---- 5. 尚书省执行（或吐槽）----
        if action in ("通过", "涂归"):
            execution = self.run_shangshu(decree, event)
            time.sleep(1)
            
            # ---- 6. 三省互驳（必触发）----
            print(f"\n{UI.YELLOW}...三省互驳开始...{UI.END}")
            # 尚书省吐槽中书省
            if True:
                self.run_debate(self.shangshu, self.zhongshu, decree)
                time.sleep(1)
                
                # 中书省反击
                self.run_debate(self.zhongshu, self.shangshu, execution)
                time.sleep(1)
                
                # 门下省拉偏架或各打五十大板
                self.run_debate(self.menxia, self.zhongshu, f"关于执行难度的争论：{execution}")
                time.sleep(1)

        # ---- 7. 皇帝裁决 ----
        choice = cli_choice
        if not choice:
            print(f"\n{UI.RED}{UI.BOLD}╔══════════════════════════════════════════════════════════╗")
            print(f"║  朝会已近尾声，请陛下裁决：                              ║")
            print(f"║  [1] 采纳中书省方案（激进）                            ║")
            print(f"║  [2] 采纳门下省意见（保守）                            ║")
            print(f"║  [3] 采纳尚书省执行案（务实）                          ║")
            print(f"║  [4] 综合三省，朕另有圣裁                              ║")
            print(f"║  [5] 退朝，明日再议                                    ║")
            print(f"╚══════════════════════════════════════════════════════════╝{UI.END}")
            
            try:
                choice = input(f"{UI.RED}陛下请选择(1-5): {UI.END}").strip()
            except (EOFError, KeyboardInterrupt):
                choice = "5"

        resolutions = {
            "1": "准中书省所奏，依制书行事，六部听令！",
            "2": "门下省所言甚是，此案搁置，从长计议。",
            "3": "尚书省务实可嘉，就依部牒执行，中书省不得异议。",
            "4": "朕意已决：取中书省之胆、门下省之慎、尚书省之实，着三省合议后呈递最终稿。",
            "5": "朕今日乏了，退朝——"
        }
        
        res = resolutions.get(choice, "朕今日乏了，退朝——")
        UI.decree(res)
        self._log("皇帝", res)

        # ---- 8. 存档 ----
        self._save_session(emperor_will, res)

    def _save_session(self, topic: str, resolution: str):
        """保存朝会记录"""
        output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
        os.makedirs(output_dir, exist_ok=True)
        filename = os.path.join(output_dir, f"imperial_court_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        record = {
            "time": datetime.now().isoformat(),
            "topic": topic,
            "resolution": resolution,
            "rounds": self.round_count,
            "transcript": self.court_log
        }
        try:
            with open(filename, "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False, indent=2)
            print(f"\n{UI.GREEN}朝会记录已存档: {filename}{UI.END}")
        except Exception as e:
            print(f"\n{UI.YELLOW}存档失败: {e}{UI.END}")


# ==================== 主入口 ====================
def main():
    parser = argparse.ArgumentParser(description="大唐数字朝堂 - 三省Agent协作框架")
    parser.add_argument("-k", "--key", help="Kimi API Key")
    parser.add_argument("-t", "--topic", default="", help="皇帝旨意（如：北方突厥犯边）")
    parser.add_argument("-c", "--choice", default="", help="皇帝裁决(1-5)")
    args = parser.parse_args()

    key = args.key or os.getenv("DEEPSEEK_API_KEY") or os.getenv("KIMI_API_KEY") or API_KEY
    if not key or key == "YOUR_API_KEY_HERE":
        print(f"{UI.YELLOW}警告: 请设置环境变量 DEEPSEEK_API_KEY 或使用 -k 参数传入API Key{UI.END}")
        print("获取方式: https://platform.deepseek.com/")
        key = input("请输入 DeepSeek API Key（或直接回车退出）: ").strip()
        if not key:
            return

    court = ImperialCourt(key)
    
    while True:
        try:
            court.session(cli_topic=args.topic, cli_choice=args.choice)
            print("\n" + "="*60)
            again = input("是否再开朝会？(y/n): ").strip().lower()
            if again != 'y':
                print("退朝。吾皇万岁万岁万万岁。")
                break
            court.court_log.clear()
            court.round_count = 0
        except KeyboardInterrupt:
            print("\n\n紧急退朝！")
            break
        except Exception as e:
            print(f"\n{UI.RED}朝堂混乱: {e}{UI.END}")
            break


if __name__ == "__main__":
    main()