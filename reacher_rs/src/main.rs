use check_if_email_exists::{check_email, initialize_crypto_provider, CheckEmailInputBuilder};
use serde_json::json;
use std::io::{self, BufRead};

#[tokio::main]
async fn main() {
    initialize_crypto_provider();
    let stdin = io::stdin();
    for line in stdin.lock().lines() {
        if let Ok(email) = line {
            let email = email.trim();
            if email.is_empty() {
                continue;
            }
            match CheckEmailInputBuilder::default()
                .to_email(email.to_string())
                .build()
            {
                Ok(input) => {
                    let result = check_email(&input).await;
                    let output = json!({
                        "email": email,
                        "status": "success",
                        "result": result
                    });
                    println!("{}", output);
                }
                Err(err) => {
                    let output = json!({
                        "email": email,
                        "status": "error",
                        "error": format!("{:?}", err)
                    });
                    println!("{}", output);
                }
            }
        }
    }
}
