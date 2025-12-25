"""æ°é»æ¿ç­è®­ç»ä»ªè¡¨æ¿

æä¾æ°é»åæ¿ç­æ°æ®çè®­ç»ç®¡ççé¢ï¼
- è®­ç»ä»»å¡ç®¡ç
- æ°æ®é¢å¤ç
- æ¨¡åè®­ç»çæ§
- ç»æè¯ä¼°
"""

from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st

from zui.base.base_page import BasePage


class NewsPolicyTrainingDashboard(BasePage):
    """æ°é»æ¿ç­è®­ç»ä»ªè¡¨æ¿

    ç®¡çæ°é»åæ¿ç­æ°æ®çæºå¨å­¦ä¹ è®­ç»æµç¨
    """

    def __init__(self, config_manager=None):
        """åå§åæ°é»æ¿ç­è®­ç»ä»ªè¡¨æ¿

        Args:
            config_manager: éç½®ç®¡çå¨

        """
        super().__init__("news_policy_training", "æ°é»æ¿ç­è®­ç»", config_manager)
        self._training_tasks = []
        self._models = []

    def render(self) -> None:
        """æ¸²ææ°é»æ¿ç­è®­ç»ä»ªè¡¨æ¿"""
        st.title("ð° æ°é»æ¿ç­è®­ç»ä»ªè¡¨æ¿")

        # åå»ºæ ç­¾é¡µ
        tab1, tab2, tab3, tab4 = st.tabs(
            [
                "è®­ç»ä»»å¡",
                "æ°æ®é¢å¤ç",
                "æ¨¡åçæ§",
                "ç»æè¯ä¼°",
            ]
        )

        with tab1:
            self._render_training_tasks()

        with tab2:
            self._render_data_preprocessing()

        with tab3:
            self._render_model_monitoring()

        with tab4:
            self._render_result_evaluation()

    def _render_training_tasks(self):
        """æ¸²æè®­ç»ä»»å¡ç®¡ç"""
        st.subheader("è®­ç»ä»»å¡ç®¡ç")

        # ä»»å¡åå»ºåºå
        with st.expander("åå»ºæ°è®­ç»ä»»å¡", expanded=False):
            col1, col2 = st.columns(2)

            with col1:
                task_name = st.text_input("ä»»å¡åç§°")
                data_source = st.selectbox(
                    "æ°æ®æº",
                    ["æ°é»æ°æ®", "æ¿ç­ææ¡£", "æ··åæ°æ®"],
                )
                model_type = st.selectbox(
                    "æ¨¡åç±»å",
                    ["BERT", "GPT", "RoBERTa", "èªå®ä¹"],
                )

            with col2:
                training_epochs = st.number_input("è®­ç»è½®æ°", min_value=1, value=10)
                batch_size = st.number_input("æ¹æ¬¡å¤§å°", min_value=1, value=32)
                learning_rate = st.number_input(
                    "å­¦ä¹ ç",
                    min_value=0.0001,
                    max_value=0.1,
                    value=0.001,
                    format="%.4f",
                )

            if st.button("åå»ºè®­ç»ä»»å¡"):
                self._create_training_task(
                    task_name,
                    data_source,
                    model_type,
                    training_epochs,
                    batch_size,
                    learning_rate,
                )

        # ç°æä»»å¡åè¡¨
        st.subheader("å½åè®­ç»ä»»å¡")
        tasks = self._get_training_tasks()

        if tasks:
            task_df = pd.DataFrame(tasks)
            st.dataframe(task_df, use_container_width=True)

            # ä»»å¡æä½
            selected_task = st.selectbox(
                "éæ©ä»»å¡è¿è¡æä½",
                options=range(len(tasks)),
                format_func=lambda x: tasks[x]["name"],
            )

            col1, col2, col3 = st.columns(3)
            with col1:
                if st.button("å¼å§è®­ç»"):
                    self._start_training(selected_task)
            with col2:
                if st.button("æåè®­ç»"):
                    self._pause_training(selected_task)
            with col3:
                if st.button("åæ­¢è®­ç»"):
                    self._stop_training(selected_task)
        else:
            st.info("ææ è®­ç»ä»»å¡")

    def _render_data_preprocessing(self):
        """æ¸²ææ°æ®é¢å¤ç"""
        st.subheader("æ°æ®é¢å¤ç")

        # æ°æ®æºéæ©
        data_source = st.selectbox(
            "éæ©æ°æ®æº",
            ["æ°é»æ°æ®é", "æ¿ç­ææ¡£é", "åå²è®­ç»æ°æ®"],
        )

        # é¢å¤çéé¡¹
        st.subheader("é¢å¤çéé¡¹")

        col1, col2 = st.columns(2)

        with col1:
            st.checkbox("ææ¬æ¸æ´", value=True)
            st.checkbox("å»é¤åç¨è¯", value=True)
            st.checkbox("è¯å¹²æå", value=False)
            st.checkbox("è¯æ§æ æ³¨", value=False)

        with col2:
            st.checkbox("åè¯å¤ç", value=True)
            st.checkbox("å®ä½è¯å«", value=False)
            st.checkbox("ææåæ", value=False)
            st.checkbox("å³é®è¯æå", value=False)

        # é¢å¤çåæ°
        st.subheader("é¢å¤çåæ°")

        col1, col2, col3 = st.columns(3)

        with col1:
            max_length = st.number_input("æå¤§ææ¬é¿åº¦", min_value=50, value=512)

        with col2:
            min_frequency = st.number_input("æå°è¯é¢", min_value=1, value=2)

        with col3:
            vocab_size = st.number_input("è¯æ±è¡¨å¤§å°", min_value=1000, value=30000)

        # æ§è¡é¢å¤ç
        if st.button("å¼å§é¢å¤ç"):
            self._start_preprocessing(data_source, max_length, min_frequency, vocab_size)

        # é¢å¤çç¶æ
        self._show_preprocessing_status()

    def _render_model_monitoring(self):
        """æ¸²ææ¨¡åçæ§"""
        st.subheader("æ¨¡åè®­ç»çæ§")

        # éæ©çæ§çæ¨¡å
        models = self._get_active_models()

        if models:
            selected_model = st.selectbox(
                "éæ©æ¨¡å",
                options=models,
                format_func=lambda x: x["name"],
            )

            # è®­ç»ææ 
            st.subheader("è®­ç»ææ ")

            col1, col2, col3, col4 = st.columns(4)

            with col1:
                st.metric("å½åè½®æ°", selected_model.get("current_epoch", 0))

            with col2:
                st.metric("è®­ç»æå¤±", f"{selected_model.get('train_loss', 0):.4f}")

            with col3:
                st.metric("éªè¯æå¤±", f"{selected_model.get('val_loss', 0):.4f}")

            with col4:
                st.metric("åç¡®ç", f"{selected_model.get('accuracy', 0):.2%}")

            # è®­ç»æ²çº¿
            st.subheader("è®­ç»æ²çº¿")

            # è¿éåºè¯¥æ¾ç¤ºå®éçè®­ç»æ²çº¿å¾
            st.info("è®­ç»æ²çº¿å¾åè½å¼åä¸­...")

            # æ¨¡åç¶æ
            st.subheader("æ¨¡åç¶æ")
            status = selected_model.get("status", "unknown")

            if status == "training":
                st.success("ð¢ æ­£å¨è®­ç»")
            elif status == "paused":
                st.warning("ð¡ å·²æå")
            elif status == "completed":
                st.info("ðµ è®­ç»å®æ")
            elif status == "failed":
                st.error("ð´ è®­ç»å¤±è´¥")
            else:
                st.info("âª ç¶ææªç¥")
        else:
            st.info("ææ æ´»è·çè®­ç»æ¨¡å")

    def _render_result_evaluation(self):
        """æ¸²æç»æè¯ä¼°"""
        st.subheader("è®­ç»ç»æè¯ä¼°")

        # éæ©è¯ä¼°çæ¨¡å
        completed_models = self._get_completed_models()

        if completed_models:
            selected_model = st.selectbox(
                "éæ©å·²å®æçæ¨¡å",
                options=completed_models,
                format_func=lambda x: x["name"],
            )

            # è¯ä¼°ææ 
            st.subheader("è¯ä¼°ææ ")

            col1, col2, col3, col4 = st.columns(4)

            with col1:
                st.metric("åç¡®ç", f"{selected_model.get('accuracy', 0):.2%}")

            with col2:
                st.metric("ç²¾ç¡®ç", f"{selected_model.get('precision', 0):.2%}")

            with col3:
                st.metric("å¬åç", f"{selected_model.get('recall', 0):.2%}")

            with col4:
                st.metric("F1åæ°", f"{selected_model.get('f1_score', 0):.2%}")

            # æ··æ·ç©éµ
            st.subheader("æ··æ·ç©éµ")
            st.info("æ··æ·ç©éµæ¾ç¤ºåè½å¼åä¸­...")

            # é¢æµç¤ºä¾
            st.subheader("é¢æµç¤ºä¾")

            test_text = st.text_area("è¾å¥æµè¯ææ¬", height=100)

            if st.button("è¿è¡é¢æµ") and test_text:
                prediction = self._predict_text(selected_model, test_text)
                st.write(f"é¢æµç»æ: {prediction}")

            # æ¨¡åå¯¼åº
            st.subheader("æ¨¡åå¯¼åº")

            col1, col2 = st.columns(2)

            with col1:
                if st.button("å¯¼åºæ¨¡å"):
                    self._export_model(selected_model)

            with col2:
                if st.button("çææ¥å"):
                    self._generate_report(selected_model)
        else:
            st.info("ææ å·²å®æçè®­ç»æ¨¡å")

    def _create_training_task(self, name, data_source, model_type, epochs, batch_size, lr):
        """åå»ºè®­ç»ä»»å¡"""
        task = {
            "id": len(self._training_tasks) + 1,
            "name": name,
            "data_source": data_source,
            "model_type": model_type,
            "epochs": epochs,
            "batch_size": batch_size,
            "learning_rate": lr,
            "status": "created",
            "created_at": datetime.now(),
            "progress": 0,
        }
        self._training_tasks.append(task)
        st.success(f"è®­ç»ä»»å¡ '{name}' åå»ºæåï¼")

    def _get_training_tasks(self) -> list[dict[str, Any]]:
        """è·åè®­ç»ä»»å¡åè¡¨"""
        return [
            {
                "name": task["name"],
                "data_source": task["data_source"],
                "model_type": task["model_type"],
                "status": task["status"],
                "progress": f"{task['progress']:.1%}",
                "created_at": task["created_at"].strftime("%Y-%m-%d %H:%M"),
            }
            for task in self._training_tasks
        ]

    def _start_training(self, task_index):
        """å¼å§è®­ç»"""
        if task_index < len(self._training_tasks):
            self._training_tasks[task_index]["status"] = "training"
            st.success("è®­ç»å·²å¼å§ï¼")

    def _pause_training(self, task_index):
        """æåè®­ç»"""
        if task_index < len(self._training_tasks):
            self._training_tasks[task_index]["status"] = "paused"
            st.warning("è®­ç»å·²æåï¼")

    def _stop_training(self, task_index):
        """åæ­¢è®­ç»"""
        if task_index < len(self._training_tasks):
            self._training_tasks[task_index]["status"] = "stopped"
            st.error("è®­ç»å·²åæ­¢ï¼")

    def _start_preprocessing(self, data_source, max_length, min_frequency, vocab_size):
        """å¼å§æ°æ®é¢å¤ç"""
        st.info(f"å¼å§é¢å¤ç {data_source}...")
        # è¿éåºè¯¥å®ç°å®éçé¢å¤çé»è¾

    def _show_preprocessing_status(self):
        """æ¾ç¤ºé¢å¤çç¶æ"""
        st.subheader("é¢å¤çç¶æ")
        st.info("é¢å¤çç¶æçæ§åè½å¼åä¸­...")

    def _get_active_models(self) -> list[dict[str, Any]]:
        """è·åæ´»è·æ¨¡ååè¡¨"""
        # è¿åæ¨¡ææ°æ®
        return [
            {
                "name": "BERTæ°é»åç±»æ¨¡å",
                "current_epoch": 5,
                "train_loss": 0.2345,
                "val_loss": 0.2678,
                "accuracy": 0.8756,
                "status": "training",
            },
        ]

    def _get_completed_models(self) -> list[dict[str, Any]]:
        """è·åå·²å®ææ¨¡ååè¡¨"""
        # è¿åæ¨¡ææ°æ®
        return [
            {
                "name": "BERTæ¿ç­åææ¨¡å",
                "accuracy": 0.9123,
                "precision": 0.8945,
                "recall": 0.9234,
                "f1_score": 0.9087,
                "status": "completed",
            },
        ]

    def _predict_text(self, model, text) -> str:
        """å¯¹ææ¬è¿è¡é¢æµ"""
        # è¿éåºè¯¥å®ç°å®éçé¢æµé»è¾
        return "æ­£é¢ææ (ç½®ä¿¡åº¦: 85.6%)"

    def _export_model(self, model):
        """å¯¼åºæ¨¡å"""
        st.success(f"æ¨¡å '{model['name']}' å¯¼åºæåï¼")

    def _generate_report(self, model):
        """çæè¯ä¼°æ¥å"""
        st.success(f"æ¨¡å '{model['name']}' è¯ä¼°æ¥åçææåï¼")
