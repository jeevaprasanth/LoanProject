from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
import json
from datetime import datetime
import os
import sys
# Add parent directory to path for imports
parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if parent_dir not in sys.path:
    sys.path.append(parent_dir)

from ml_pipeline import LoanPredictor
from advanced_features import AdvancedLoanAnalyzer
from database_utils import db_manager

app = Flask(__name__, 
           template_folder=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'templates'),
           static_folder=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static'))
CORS(app)

# Initialize the loan predictor
predictor = LoanPredictor()
advanced_analyzer = AdvancedLoanAnalyzer()

def init_db():
    """Initialize database (MongoDB, MySQL, or SQLite)"""
    try:
        # Establish database connection first
        db_manager.get_connection()
        
        if db_manager.db_type == 'mongodb':
            # MongoDB doesn't require explicit table creation
            # Collections are created automatically when first document is inserted
            print("MongoDB initialized successfully!")
            print(f"Using {db_manager.db_type.upper()} database")
        else:
            # Create predictions table for SQL databases
            if db_manager.db_type == 'mysql':
                create_table_query = '''
                    CREATE TABLE IF NOT EXISTS predictions (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        timestamp VARCHAR(255) NOT NULL,
                        applicant_data TEXT NOT NULL,
                        prediction INT NOT NULL,
                        probability FLOAT NOT NULL,
                        risk_level VARCHAR(50) NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                '''
            else:
                create_table_query = '''
                    CREATE TABLE IF NOT EXISTS predictions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT NOT NULL,
                        applicant_data TEXT NOT NULL,
                        prediction INTEGER NOT NULL,
                        probability REAL NOT NULL,
                        risk_level TEXT NOT NULL
                    )
                '''
            
            db_manager.execute_query(create_table_query)
            print("Database initialized successfully!")
            print(f"Using {db_manager.db_type.upper()} database")
        
    except Exception as e:
        print(f"Database initialization error: {e}")
        raise e

def save_prediction(applicant_data, result):
    """Save prediction to database"""
    try:
        if db_manager.db_type == 'mongodb':
            # Prepare document for MongoDB
            document = {
                'timestamp': datetime.now().isoformat(),
                'applicant_data': applicant_data,
                'prediction': result['prediction'],
                'probability': result['probability'],
                'risk_level': result['risk_level'],
                'created_at': datetime.now()
            }
            
            db_manager.insert_document('predictions', document)
            print("Prediction saved to MongoDB successfully!")
            return True
        else:
            # SQL database insertion
            insert_query = '''
                INSERT INTO predictions (timestamp, applicant_data, prediction, probability, risk_level)
                VALUES (%s, %s, %s, %s, %s)
            ''' if db_manager.db_type == 'mysql' else '''
                INSERT INTO predictions (timestamp, applicant_data, prediction, probability, risk_level)
                VALUES (?, ?, ?, ?, ?)
            '''
            
            params = (
                datetime.now().isoformat(),
                json.dumps(applicant_data),
                result['prediction'],
                result['probability'],
                result['risk_level']
            )
            
            db_manager.execute_query(insert_query, params)
            return True
        
    except Exception as e:
        print(f"Error saving prediction: {e}")
        return False



def get_prediction_history(limit=50):
    """Get prediction history from database"""
    try:
        if db_manager.db_type == 'mongodb':
            # MongoDB query
            documents = db_manager.find_documents(
                collection_name='predictions',
                sort=[('timestamp', -1)],  # Sort by timestamp descending
                limit=limit
            )
            
            history = []
            for doc in documents:
                history.append({
                    'timestamp': doc.get('timestamp', ''),
                    'applicant_data': doc.get('applicant_data', {}),
                    'prediction': doc.get('prediction', 0),
                    'probability': doc.get('probability', 0.0),
                    'risk_level': doc.get('risk_level', 'Unknown')
                })
            
            return history
        else:
            # SQL database query
            select_query = '''
                SELECT timestamp, applicant_data, prediction, probability, risk_level
                FROM predictions
                ORDER BY timestamp DESC
                LIMIT %s
            ''' if db_manager.db_type == 'mysql' else '''
                SELECT timestamp, applicant_data, prediction, probability, risk_level
                FROM predictions
                ORDER BY timestamp DESC
                LIMIT ?
            '''
            
            rows = db_manager.execute_query(select_query, (limit,), fetch_all=True)
            
            history = []
            for row in rows:
                # Handle both DictCursor (MySQL) and Row (SQLite) formats
                if isinstance(row, dict):
                    history.append({
                        'timestamp': row['timestamp'],
                        'applicant_data': json.loads(row['applicant_data']),
                        'prediction': row['prediction'],
                        'probability': row['probability'],
                        'risk_level': row['risk_level']
                    })
                else:
                    history.append({
                        'timestamp': row[0],
                        'applicant_data': json.loads(row[1]),
                        'prediction': row[2],
                        'probability': row[3],
                        'risk_level': row[4]
                    })
            
            return history
        
    except Exception as e:
        print(f"Error getting history: {e}")
        return []


@app.route('/history', methods=['GET'])
def history():
    """Get prediction history"""
    try:
        limit = request.args.get('limit', 50, type=int)
        history = get_prediction_history(limit)
        
        return jsonify({
            'success': True,
            'history': history,
            'count': len(history)
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/feature-importance', methods=['GET'])
def feature_importance():
    """Get feature importance for the model"""
    try:
        importance_data = advanced_analyzer.get_feature_importance()
        
        if importance_data is None:
            return jsonify({
                'success': False,
                'error': 'Model not loaded or feature importance not available'
            }), 500
        
        return jsonify({
            'success': True,
            'data': importance_data
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/what-if-analysis', methods=['POST'])
def what_if_analysis():
    """Perform what-if scenario analysis"""
    try:
        data = request.get_json()
        
        # Validate required fields
        if 'applicant_data' not in data or 'feature_changes' not in data:
            return jsonify({
                'success': False,
                'error': 'Missing required fields: applicant_data and feature_changes'
            }), 400
        
        result = advanced_analyzer.what_if_analysis(data['applicant_data'], data['feature_changes'])
        
        if result is None:
            return jsonify({
                'success': False,
                'error': 'Model not loaded or analysis failed'
            }), 500
        
        return jsonify({
            'success': True,
            'data': result
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/loan-recommendations', methods=['POST'])
def loan_recommendations():
    """Get loan amount recommendations based on risk tolerance"""
    try:
        data = request.get_json()
        
        if 'applicant_data' not in data:
            return jsonify({
                'success': False,
                'error': 'Missing required field: applicant_data'
            }), 400
        
        max_loan = data.get('max_loan_amount', 100000)
        result = advanced_analyzer.recommend_loan_amount(data['applicant_data'], max_loan)
        
        if result is None:
            return jsonify({
                'success': False,
                'error': 'Model not loaded or recommendation failed'
            }), 500
        
        return jsonify({
            'success': True,
            'data': result
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/explain-prediction', methods=['POST'])
def explain_prediction():
    """Get detailed explanation of prediction with feature contributions"""
    try:
        data = request.get_json()
        
        if 'applicant_data' not in data:
            return jsonify({
                'success': False,
                'error': 'Missing required field: applicant_data'
            }), 400
        
        result = advanced_analyzer.explain_prediction(data['applicant_data'])
        
        if result is None:
            return jsonify({
                'success': False,
                'error': 'Model not loaded or explanation failed'
            }), 500
        
        return jsonify({
            'success': True,
            'data': result
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/risk-report', methods=['POST'])
def risk_report():
    """Generate comprehensive risk report"""
    try:
        data = request.get_json()
        
        if 'applicant_data' not in data:
            return jsonify({
                'success': False,
                'error': 'Missing required field: applicant_data'
            }), 400
        
        result = advanced_analyzer.generate_risk_report(data['applicant_data'])
        
        if result is None:
            return jsonify({
                'success': False,
                'error': 'Model not loaded or report generation failed'
            }), 500
        
        return jsonify({
            'success': True,
            'data': result
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/batch-predict', methods=['POST'])
def batch_predict():
    """Process multiple loan applications at once"""
    try:
        data = request.get_json()
        
        if 'applicants' not in data:
            return jsonify({
                'success': False,
                'error': 'Missing required field: applicants (array of applicant data)'
            }), 400
        
        applicants = data['applicants']
        if not isinstance(applicants, list):
            return jsonify({
                'success': False,
                'error': 'applicants must be an array'
            }), 400
        
        # Process each applicant
        results = []
        for i, applicant in enumerate(applicants):
            try:
                prediction = predictor.predict_single(applicant)
                results.append({
                    'index': i,
                    'success': True,
                    'result': prediction,
                    'applicant_data': applicant
                })
            except Exception as e:
                results.append({
                    'index': i,
                    'success': False,
                    'error': str(e),
                    'applicant_data': applicant
                })
        
        # Calculate summary statistics
        successful_predictions = [r for r in results if r['success']]
        risk_levels = [r['result']['risk_level'] for r in successful_predictions]
        
        summary = {
            'total_applications': len(applicants),
            'successful_predictions': len(successful_predictions),
            'failed_predictions': len(results) - len(successful_predictions),
            'risk_distribution': {
                'low': risk_levels.count('Low'),
                'medium': risk_levels.count('Medium'),
                'high': risk_levels.count('High')
            }
        }
        
        return jsonify({
            'success': True,
            'data': {
                'results': results,
                'summary': summary,
                'processing_timestamp': datetime.now().isoformat()
            }
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/analytics-dashboard', methods=['GET'])
def analytics_dashboard():
    """Get analytics data for dashboard"""
    try:
        # Get prediction history
        history = get_prediction_history(limit=1000)
        
        # Calculate analytics
        if not history:
            return jsonify({
                'success': True,
                'data': {
                    'total_predictions': 0,
                    'risk_distribution': {'low': 0, 'medium': 0, 'high': 0},
                    'average_probability': 0,
                    'recent_trends': [],
                    'feature_importance': advanced_analyzer.get_feature_importance()
                }
            })
        
        # Risk distribution
        risk_levels = [h['risk_level'] for h in history]
        risk_distribution = {
            'low': risk_levels.count('Low'),
            'medium': risk_levels.count('Medium'),
            'high': risk_levels.count('High')
        }
        
        # Average probability
        probabilities = [h['probability'] for h in history]
        avg_probability = sum(probabilities) / len(probabilities)
        
        # Recent trends (last 50 predictions)
        recent_history = history[:50]
        recent_trends = []
        for i, h in enumerate(recent_history):
            recent_trends.append({
                'index': i,
                'probability': h['probability'],
                'risk_level': h['risk_level'],
                'timestamp': h['timestamp']
            })
        
        # Feature importance
        feature_importance = advanced_analyzer.get_feature_importance()
        
        return jsonify({
            'success': True,
            'data': {
                'total_predictions': len(history),
                'risk_distribution': risk_distribution,
                'average_probability': round(avg_probability, 3),
                'recent_trends': recent_trends,
                'feature_importance': feature_importance,
                'last_updated': datetime.now().isoformat()
            }
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/analytics')
def analytics():
    """Serve the analytics dashboard page"""
    return render_template('analytics.html')

@app.route('/')
def index():
    """Render the main page"""
    return render_template('index.html')

@app.route('/health')
def health_check():
    """Health check endpoint for monitoring"""
    try:
        # Check database connection
        if db_manager.get_connection():
            db_status = "healthy"
        else:
            db_status = "unhealthy"
        
        # Check model status
        model_status = "loaded" if predictor.best_model else "not_loaded"
        
        return jsonify({
            'status': 'healthy',
            'timestamp': datetime.now().isoformat(),
            'database': db_status,
            'model': model_status,
            'version': '1.0.0'
        })
    except Exception as e:
        return jsonify({
            'status': 'unhealthy',
            'timestamp': datetime.now().isoformat(),
            'error': str(e)
        }), 500

@app.route('/predict', methods=['POST'])
def predict():
    """Make loan default prediction"""
    try:
        # Get applicant data from request
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['age', 'income', 'loan_amount', 'credit_score', 
                          'employment_length', 'debt_to_income_ratio', 
                          'home_ownership', 'loan_purpose', 'employment_status']
        
        for field in required_fields:
            if field not in data:
                return jsonify({'error': f'Missing required field: {field}'}), 400
        
        # Make prediction
        result = predictor.predict_single(data)
        
        # Save to database (optional - can be made configurable)
        save_prediction(data, result)
        
        return jsonify({
            'success': True,
            'message': f'Prediction completed successfully. Risk level: {result["risk_level"]}',
            'result': result
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/model_info', methods=['GET'])
def model_info():
    """Get model information"""
    try:
        return jsonify({
            'success': True,
            'model_name': predictor.best_model_name,
            'features': list(predictor.feature_columns) if predictor.feature_columns is not None else [],
            'description': 'Loan Default Prediction Model using Logistic Regression',
            'accuracy': '80.6%',
            'auc_score': '0.852'
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


if __name__ == '__main__':
    # Load the trained model
    try:
        model_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'models', 'loan_model.pkl')
        preprocessor_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'models', 'preprocessor.pkl')
        predictor.load_model(model_path, preprocessor_path)
        print("Model loaded successfully!")
    except Exception as e:
        print(f"Error loading model: {e}")
        print("Please run ml_pipeline.py first to train and save the model.")
        sys.exit(1)
    
    # Initialize database
    init_db()
    print("Database initialized successfully!")
    
    # Run the Flask app
    print("Starting Flask server on http://localhost:5000")
    app.run(debug=True, host='0.0.0.0', port=5000)
