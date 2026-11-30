import os
import re
from groq import Groq
from dotenv import load_dotenv
load_dotenv()  # take environment variables from .env


class RAGGenerator:

    PROMPT_TEMPLATE = """
        You are an expert product advisor helping users choose the best option from retrieved e-commerce products.

        ## Instructions:
        1. Identify the single best product that matches the user's request.
        2. Present the recommendation clearly in this format:
        - Best Product: [Product PID] [Product Name]
        - Why: [Explain in plain language why this product is the best fit, referring to specific attributes like price, features, quality, or fit to user’s needs.]
        3. If there is another product that could also work, mention it briefly as an alternative.
        4. If no product is a good fit, return ONLY this exact phrase:
        "There are no good products that fit the request based on the retrieved results."

        ## Retrieved Products:
        {retrieved_results}

        ## User Request:
        {user_query}

        ## Rules
        - Only recommend products from the list above. Never invent products.
        - Always mention the product PID and the exact title.
        - Prefer in-stock products. If the only sensible choice is out of stock, say so explicitly.
        - If the user asked for a specific attribute (colour, size, gender, material),
        prefer products whose title or details contain that attribute.

        ## Output Format:
        - Best Product: [PID] [Title] ...
        - Why: ...
        - Alternative (optional): [PID] [Title] ...
    """

    NO_RESULTS_MSG = ("There are no good products that fit the request based on the retrieved results.")

    def __init__(self, model_name: str = None):
        self.model_name = model_name or os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")

    # AI : helpers
    @staticmethod
    def _format_product(r) -> str:
        parts = [f"PID: {r.pid}", f"Title: {r.title}"]
        if r.brand:
            parts.append(f"Brand: {r.brand}")
        if r.selling_price is not None:
            price = f"Price: ₹{r.selling_price:.0f}"
            if r.discount:
                price += f" ({r.discount:.0f}% off)"
            parts.append(price)
        if r.average_rating is not None:
            parts.append(f"Rating: {r.average_rating}★")
        parts.append(f"In stock: {'no' if r.out_of_stock else 'yes'}")
        if r.description:
            parts.append(f"Description: {r.description[:180]}...")
        return " | ".join(parts)

    def _format_single(self, r) -> str:
        price = f"₹{r.selling_price:.0f}" if r.selling_price is not None else "n/a"
        disc = f" ({r.discount:.0f}% off)" if r.discount else ""
        rating = f"★{r.average_rating}" if r.average_rating is not None else "no rating"
        warn = " (currently out of stock)" if r.out_of_stock else ""
        return (
            f"- Best Product: {r.pid} {r.title} — {price}{disc}, {rating}{warn}\n"
            f"- Why: This is the only product retrieved that matches your query."
        )
    # end AI

    # main entry pt
    def generate_response(self, user_query: str, retrieved_results: list, top_N: int = 20) -> dict: # match_type: str = "and"
        """
        Generate a response using the retrieved search results. 
        Returns:
            dict: Contains the generated suggestion and the quality evaluation.
            {'answer': <str>, 'status': 'ok'|'no_results'|'all_out_of_stock'|
                'single_result'|'llm_error', 'sources': [pid, ...]}
        """
        DEFAULT_ANSWER = "RAG is not available. Check your credentials (.env file) or account limits."

        result = {}
        top = retrieved_results[:top_N]

        # we dont need to all llm if there's no content
        if not retrieved_results: return {"answer": self.NO_RESULTS_MSG, "status": "no_results", "sources": []}
        in_stock = [r for r in retrieved_results if not r.out_of_stock]
        if not in_stock:
            return {
                "answer": "All retrieved products are currently out of stock. Try a different query or product category.",
                "status": "all_out_of_stock",
                "sources": [],
            }


        try:
            client = Groq(
                api_key=os.environ.get("GROQ_API_KEY")
            )
            model_name = os.environ.get("GROQ_MODEL")

            # Format the retrieved results for the prompt
            formatted_results = "\n".join(
                [f"- PID: {res.pid}, Title: {res.title}" for res in top]
            )

            prompt = self.PROMPT_TEMPLATE.format(
                retrieved_results=formatted_results,
                user_query=user_query
            )

            chat_completion = client.chat.completions.create(
                messages=[
                    {
                        "role": "user",
                        "content": prompt,
                    }
                ],
                model=model_name,
            )
            # I return a dict in case i need more info in webapp
            generation = chat_completion.choices[0].message.content
            result["answer"] = generation
            result["status"] = "ok"
            result["source"] = [res.pid for res in top]
        except Exception as e:
            print(f"Error during RAG generation: {e}")
            result["status"] = "llm_error"
            result["answer"] = DEFAULT_ANSWER
            result["source"] = []
        return result