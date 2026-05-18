"""
CLI 信息收集器 - 通过命令行与用户交互
"""
from typing import Dict, List
from .base import BaseCollector


class CLICollector(BaseCollector):
    """
    CLI 信息收集器 - 通过命令行收集用户输入
    """

    def collect_interview(
        self,
        questions: List[str],
        **kwargs
    ) -> Dict[str, str]:
        """
        通过 CLI 收集访谈记录
        """
        print("\n" + "=" * 60)
        print("📝 访谈记录收集")
        print("=" * 60)
        print(f"共 {len(questions)} 个问题需要回答\n")

        interview_records = {}

        for idx, question in enumerate(questions, 1):
            print(f"\n问题 {idx}/{len(questions)}:")
            print(f"  {question}")

            while True:
                answer = input("  请输入回答 (输入 'skip' 跳过, 'quit' 退出): ").strip()

                if answer.lower() == 'quit':
                    print("\n⚠️  已退出访谈收集")
                    return interview_records
                elif answer.lower() == 'skip':
                    print("  ⏭️  已跳过此问题")
                    interview_records[question] = "(跳过)"
                    break
                elif answer:
                    interview_records[question] = answer
                    break
                else:
                    print("  ❌  回答不能为空，请重新输入")

        print("\n✅ 访谈记录收集完成！")
        return interview_records

    def collect_documents(
        self,
        document_list: List[str],
        **kwargs
    ) -> Dict[str, str]:
        """
        通过 CLI 收集文件摘要
        """
        print("\n" + "=" * 60)
        print("📁 文件收集")
        print("=" * 60)
        print(f"共 {len(document_list)} 个文件需要收集\n")

        collected_documents = {}

        for idx, doc_name in enumerate(document_list, 1):
            print(f"\n文件 {idx}/{len(document_list)}:")
            print(f"  {doc_name}")

            while True:
                summary = input("  请输入文件内容摘要 (输入 'skip' 跳过, 'quit' 退出): ").strip()

                if summary.lower() == 'quit':
                    print("\n⚠️  已退出文件收集")
                    return collected_documents
                elif summary.lower() == 'skip':
                    print("  ⏭️  已跳过此文件")
                    collected_documents[doc_name] = "(跳过)"
                    break
                elif summary:
                    collected_documents[doc_name] = summary
                    break
                else:
                    print("  ❌  摘要不能为空，请重新输入")

        print("\n✅ 文件收集完成！")
        return collected_documents
