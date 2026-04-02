import os
from dotenv import load_dotenv
from crewai import Agent, Task, Crew, Process

# 載入 .env 檔案中的環境變數
load_dotenv()

def main():
    print("正在初始化 CrewAI Hello World 測試...\n")

    # 確認有載入到 API Key
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key or api_key == "test_api_key_for_now" or api_key == "your_openai_api_key_here":
        print("警告: 偵測到您尚未設定有效的 OPENAI_API_KEY。")
        print("為了讓 CrewAI 能正常呼叫 LLM，請在 .env 檔案中填入您真實的 OpenAI API Key。")
        print("此腳本將展示框架初始化，但由於缺乏有效的 API Key，呼叫可能會失敗。\n")

    # 建立一個簡單的 Agent
    hello_agent = Agent(
        role='Greeting Expert',
        goal='Provide a warm and friendly greeting message',
        backstory='You are a friendly AI designed to test the CrewAI framework installation.',
        verbose=True,
        allow_delegation=False
    )

    # 建立一個簡單的 Task
    hello_task = Task(
        description='Generate a short and creative "Hello World" style greeting message for a developer who just installed CrewAI.',
        expected_output='A short, creative "Hello World" greeting message.',
        agent=hello_agent
    )

    # 組合 Agent 和 Task 成為一個 Crew
    crew = Crew(
        agents=[hello_agent],
        tasks=[hello_task],
        process=Process.sequential,
        verbose=True
    )

    # 啟動 Crew
    try:
        print("--- 開始執行 Crew ---")
        result = crew.kickoff()
        print("\n--- 執行結果 ---")
        print(result)
        print("\n恭喜！CrewAI 環境建置與腳本執行成功！")
    except Exception as e:
        print("\n執行過程中發生錯誤。這通常是因為沒有設定有效的 OPENAI_API_KEY。")
        print("詳細錯誤訊息:")
        print(str(e))

if __name__ == "__main__":
    main()
