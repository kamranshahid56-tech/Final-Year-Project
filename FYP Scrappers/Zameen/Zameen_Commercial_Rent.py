import requests
import json
import re
from bs4 import BeautifulSoup
import time
from urllib.parse import urljoin, urlparse
import os
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

class ZameenCommercialRentScraper:
    def __init__(self):
        self.base_url = "https://www.zameen.com"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        })
        self.lock = threading.Lock()
        self.all_properties = []
        
    def get_page_data(self, city_name, city_num, page_num=1):
        """Fetch page data from Zameen rental commercial property listings"""
        url = f"https://www.zameen.com/Commercial/{city_name}-{city_num}-{page_num}.html?purpose=for-rent"
        
        try:
            response = self.session.get(url)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            print(f"Error fetching page {page_num}: {e}")
            return None
    
    def extract_json_data(self, html_content):
        """Extract JSON data from script tags containing property data"""
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Look for script tags that might contain the property data
        script_tags = soup.find_all('script')
        
        for script in script_tags:
            if script.string:
                # Look for hits array directly (not wrapped in content)
                if '"hits":[' in script.string:
                    try:
                        # Try to find the JSON object containing hits
                        start_idx = script.string.find('"hits":[')
                        if start_idx != -1:
                            # Find the start of the JSON object (go backwards to find opening brace)
                            json_start = script.string.rfind('{', 0, start_idx)
                            if json_start != -1:
                                # Find the matching closing brace
                                brace_count = 0
                                for i, char in enumerate(script.string[json_start:], json_start):
                                    if char == '{':
                                        brace_count += 1
                                    elif char == '}':
                                        brace_count -= 1
                                        if brace_count == 0:
                                            json_str = script.string[json_start:i+1]
                                            return json.loads(json_str)
                    except json.JSONDecodeError as e:
                        print(f"Error parsing JSON data: {e}")
                        continue
        
        return None
    
    def extract_property_data_from_html(self, html_content):
        """Extract property data from HTML structure"""
        soup = BeautifulSoup(html_content, 'html.parser')
        properties_data = []
        
        # Find all property listings
        property_listings = soup.find_all('li', {'role': 'article'})
        
        for listing in property_listings:
            try:
                # Extract property link
                link_element = listing.find('a', href=re.compile(r'/Property/'))
                property_link = ""
                if link_element:
                    href = link_element.get('href')
                    if href:
                        property_link = urljoin(self.base_url, href)
                
                # Extract area information
                area_element = listing.find('span', {'aria-label': 'Area'})
                area_size = ""
                area_unit = ""
                if area_element:
                    area_text = area_element.get_text().strip()
                    # Parse area text like "1 Kanal" or "5 Marla"
                    area_match = re.search(r'(\d+(?:\.\d+)?)\s*(\w+)', area_text)
                    if area_match:
                        area_size = area_match.group(1)
                        area_unit = area_match.group(2)
                
                # Extract image URL
                img_element = listing.find('img', {'aria-label': 'Listing photo'})
                image_url = ""
                if img_element:
                    src = img_element.get('src', '')
                    if src:
                        # Convert to the format: @https://media.zameen.com/thumbnails/280852050-800x600.webp
                        # Extract the image ID and convert to 800x600.webp format
                        img_id_match = re.search(r'/(\d+)-240x180\.jpeg', src)
                        if img_id_match:
                            img_id = img_id_match.group(1)
                            image_url = f"@https://media.zameen.com/thumbnails/{img_id}-800x600.webp"
                
                # For rental commercial properties, we may have beds and baths
                beds_element = listing.find('span', {'aria-label': 'Beds'})
                beds = beds_element.get_text().strip() if beds_element else ""
                
                baths_element = listing.find('span', {'aria-label': 'Baths'})
                baths = baths_element.get_text().strip() if baths_element else ""
                
                # Extract price (rental price)
                price_element = listing.find('span', {'aria-label': 'Price'})
                price = price_element.get_text().strip() if price_element else ""
                
                # Extract location
                location_element = listing.find('div', {'aria-label': 'Location'})
                location = location_element.get_text().strip() if location_element else ""
                
                # Extract title
                title_element = listing.find('a', {'aria-label': 'Listing link'})
                title = title_element.get('title', '') if title_element else ""
                
                properties_data.append({
                    'link': property_link,
                    'area_size': area_size,
                    'area_unit': area_unit,
                    'image_url': image_url,
                    'beds': beds,
                    'baths': baths,
                    'price': price,
                    'location': location,
                    'title': title
                })
                
            except Exception as e:
                print(f"Error extracting property data from HTML: {e}")
                continue
        
        return properties_data
    
    def extract_total_pages(self, html_content):
        """Extract total number of pages from summary text"""
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Look for summary text like "1 to 25 of 143" in the entire page text
        all_text = soup.get_text()
        matches = re.findall(r'\d+ to \d+ of \d+', all_text)
        
        if matches:
            summary_text = matches[0]
            print(f"Found summary text: {summary_text}")
            
            # Extract total number from text like "1 to 25 of 143"
            match = re.search(r'of (\d+)', summary_text)
            if match:
                total_properties = int(match.group(1))
                # Assuming 25 properties per page (standard for Zameen)
                total_pages = (total_properties + 24) // 25  # Ceiling division
                print(f"Calculated total pages: {total_pages} (from {total_properties} properties, 25 per page)")
                return total_pages
        
        # Fallback: Look for pagination text like "Page 1 of 6"
        pagination_text = soup.find(string=re.compile(r'Page \d+ of \d+'))
        if pagination_text:
            match = re.search(r'Page \d+ of (\d+)', pagination_text)
            if match:
                return int(match.group(1))
        
        return 1  # Default to 1 page if no pagination found
    
    def read_city_data(self):
        """Read city data from CSV file"""
        try:
            # Check if CSV file exists, if not return default Abbottabad data
            csv_path = 'Zameen/cities.csv'
            if os.path.exists(csv_path):
                df = pd.read_csv(csv_path)
                return df[['City', 'Number']].values.tolist()
            else:
                # Return default Abbottabad data
                return [['Abbottabad', '385']]
        except Exception as e:
            print(f"Error reading CSV file: {e}")
            return [['Abbottabad', '385']]
    
    def format_image_url(self, image_url):
        """Format Zameen image URL"""
        if not image_url:
            return ""
        
        # Zameen images are already full URLs, just add @ prefix
        return f"@{image_url}"
    
    def convert_sqft_to_marla(self, sqft):
        """Convert square feet to marla (1 marla = 272.25 sqft)"""
        if not sqft or sqft == 0:
            return 0
        return round(sqft / 272.25, 2)
    
    def process_property(self, json_data, html_data):
        """Process individual property data combining JSON and HTML data"""
        try:
            # Extract basic property information from JSON
            property_id = json_data.get('id')
            price_json = json_data.get('price', '')
            title_json = json_data.get('title', '')
            # For rental commercial properties, rooms and baths may have values
            rooms = json_data.get('rooms', 0)
            baths_json = json_data.get('baths', 0)
            area_sqft = json_data.get('area', '')
            
            # Extract rent frequency (monthly, yearly, etc.)
            rent_frequency = json_data.get('rentFrequency', '')
            
            # Extract longitude and latitude
            latitude = ""
            longitude = ""
            if 'geography' in json_data:
                geography = json_data['geography']
                latitude = geography.get('lat', '')
                longitude = geography.get('lng', '')
            
            # Extract location information from JSON
            location_parts = []
            if 'location' in json_data:
                for loc in json_data['location']:
                    if loc.get('level') == 3:  # Area level
                        location_parts.append(loc.get('name', ''))
                    elif loc.get('level') == 2:  # City level
                        location_parts.append(loc.get('name', ''))
            
            full_area_name = ', '.join(filter(None, location_parts))
            
            # Extract category information
            property_type = ""
            subtype = ""
            if 'category' in json_data:
                for cat in json_data['category']:
                    if cat.get('level') == 0:  # Main category
                        property_type = cat.get('name', '')
                    elif cat.get('level') == 1:  # Sub category
                        subtype = cat.get('name', '')
            
            # Extract POC information
            poc_name = json_data.get('contactName', '')
            poc_number = ""
            if 'phoneNumber' in json_data:
                phone_data = json_data['phoneNumber']
                poc_number = phone_data.get('mobile', '') or phone_data.get('phone', '')
            
            # Use HTML data for area, price, beds, baths, title, and image
            area_size = html_data.get('area_size', '')
            area_unit = html_data.get('area_unit', '')
            price = html_data.get('price', price_json)  # Use HTML price if available, fallback to JSON
            beds = html_data.get('beds', rooms)  # Use HTML beds if available, fallback to JSON rooms
            baths = html_data.get('baths', baths_json)  # Use HTML baths if available, fallback to JSON
            title = html_data.get('title', title_json)  # Use HTML title if available, fallback to JSON
            property_link = html_data.get('link', '')
            
            # Process images from HTML
            images = []
            html_image = html_data.get('image_url', '')
            if html_image:
                images.append(html_image)
            elif 'coverPhoto' in json_data and json_data['coverPhoto']:
                # Fallback to JSON image if HTML image not available
                cover_photo = json_data['coverPhoto']
                if 'url' in cover_photo:
                    # Convert JSON image URL to 800x600.webp format
                    original_url = cover_photo['url']
                    img_id_match = re.search(r'/(\d+)/', original_url)
                    if img_id_match:
                        img_id = img_id_match.group(1)
                        formatted_url = f"@https://media.zameen.com/thumbnails/{img_id}-800x600.webp"
                        images.append(formatted_url)
            
            return {
                "ID": property_id,
                "Price": price,
                "Rent Frequency": rent_frequency,
                "Type": property_type,
                "Subtype": subtype,
                "Area Size": area_size,
                "Area Unit": area_unit,
                "Custom Title": title,
                "Beds": beds,
                "Baths": baths,
                "Area Name": full_area_name,
                "Images": images,
                "Name of POC": poc_name,
                "Number of POC": poc_number,
                "Link": property_link,
                "Latitude": latitude,
                "Longitude": longitude
            }
        except Exception as e:
            print(f"Error processing property {json_data.get('id', 'unknown')}: {e}")
            return None
    
    def scrape_page(self, city_name, city_num, page_num=1):
        """Scrape a single page of rental commercial property listings"""
        print(f"Scraping {city_name}-{city_num} page {page_num}...")
        
        # Get page HTML
        html_content = self.get_page_data(city_name, city_num, page_num)
        if not html_content:
            return []
        
        # Extract JSON data
        json_data = self.extract_json_data(html_content)
        if not json_data:
            print(f"No JSON data found on page {page_num}")
            return []
        
        # Extract HTML data
        html_properties = self.extract_property_data_from_html(html_content)
        print(f"Found {len(html_properties)} properties in HTML")
        
        # Extract properties from the JSON data
        properties = []
        try:
            # Look for hits array - it's directly at the root level
            if 'hits' in json_data:
                hits = json_data['hits']
                print(f"Found {len(hits)} properties in hits array")
                
                # Process each property by combining JSON and HTML data
                for i, hit in enumerate(hits):
                    # Get corresponding HTML data (if available)
                    html_data = html_properties[i] if i < len(html_properties) else {}
                    
                    processed_property = self.process_property(hit, html_data)
                    if processed_property:
                        properties.append(processed_property)
            else:
                print(f"No hits array found in JSON data for page {page_num}")
                print("Debug: Saving full JSON structure for inspection...")
                with open('debug_zameen_commercial_rent_data.json', 'w', encoding='utf-8') as f:
                    json.dump(json_data, f, indent=2, ensure_ascii=False)
                print("Debug: Full JSON saved to debug_zameen_commercial_rent_data.json")
                return []
            
        except Exception as e:
            print(f"Error extracting properties from page {page_num}: {e}")
            import traceback
            traceback.print_exc()
            return []
        
        print(f"Found {len(properties)} properties on {city_name}-{city_num} page {page_num}")
        return properties
    
    def scrape_city_pages(self, city_name, city_num):
        """Scrape all pages for a specific city"""
        print(f"Starting to scrape {city_name}-{city_num}...")
        
        # Get first page to determine total pages
        html_content = self.get_page_data(city_name, city_num, 1)
        if not html_content:
            print(f"Failed to get first page for {city_name}-{city_num}")
            return []
        
        total_pages = self.extract_total_pages(html_content)
        print(f"Found {total_pages} pages for {city_name}-{city_num}")
        
        city_properties = []
        
        # Scrape all pages for this city
        for page_num in range(1, total_pages + 1):
            try:
                page_properties = self.scrape_page(city_name, city_num, page_num)
                city_properties.extend(page_properties)
                time.sleep(1)  # Be respectful to the server
            except Exception as e:
                print(f"Error scraping {city_name}-{city_num} page {page_num}: {e}")
                continue
        
        print(f"Completed {city_name}-{city_num}: {len(city_properties)} properties")
        return city_properties
    
    def scrape_page_worker(self, city_name, city_num, page_num):
        """Worker function for multi-threading"""
        try:
            properties = self.scrape_page(city_name, city_num, page_num)
            with self.lock:
                self.all_properties.extend(properties)
            return f"{city_name}-{city_num} page {page_num}: {len(properties)} properties"
        except Exception as e:
            return f"Error in {city_name}-{city_num} page {page_num}: {e}"
    
    def scrape_all_cities_multi_threaded(self, max_workers=10):
        """Scrape all cities using multi-threading"""
        city_data_list = self.read_city_data()
        if not city_data_list:
            print("No city data found in CSV file")
            return []
        
        print(f"Found {len(city_data_list)} cities to scrape")
        
        # Create a list of all tasks (city_name, city_num, page) combinations
        tasks = []
        for city_name, city_num in city_data_list:
            # Get total pages for each city
            html_content = self.get_page_data(city_name, city_num, 1)
            if html_content:
                total_pages = self.extract_total_pages(html_content)
                print(f"{city_name}-{city_num}: {total_pages} pages")
                for page_num in range(1, total_pages + 1):
                    tasks.append((city_name, city_num, page_num))
            else:
                print(f"Failed to get first page for {city_name}-{city_num}")
        
        print(f"Total tasks: {len(tasks)}")
        
        # Execute tasks with multi-threading
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Submit all tasks
            future_to_task = {
                executor.submit(self.scrape_page_worker, city_name, city_num, page_num): (city_name, city_num, page_num)
                for city_name, city_num, page_num in tasks
            }
            
            # Process completed tasks
            completed = 0
            for future in as_completed(future_to_task):
                city_name, city_num, page_num = future_to_task[future]
                try:
                    result = future.result()
                    completed += 1
                    print(f"[{completed}/{len(tasks)}] {result}")
                except Exception as e:
                    print(f"Task failed for {city_name}-{city_num} page {page_num}: {e}")
        
        print(f"Scraping completed. Total properties: {len(self.all_properties)}")
        return self.all_properties
    
    def debug_json_structure(self, data, max_depth=3, current_depth=0):
        """Debug function to explore JSON structure"""
        if current_depth >= max_depth:
            return
        
        if isinstance(data, dict):
            for key, value in data.items():
                if isinstance(value, (dict, list)):
                    print(f"{'  ' * current_depth}{key}: {type(value).__name__}")
                    if isinstance(value, list) and len(value) > 0:
                        print(f"{'  ' * (current_depth + 1)}Length: {len(value)}")
                        if len(value) > 0:
                            print(f"{'  ' * (current_depth + 1)}First item type: {type(value[0]).__name__}")
                    self.debug_json_structure(value, max_depth, current_depth + 1)
                else:
                    print(f"{'  ' * current_depth}{key}: {type(value).__name__} = {str(value)[:100]}")
        elif isinstance(data, list) and len(data) > 0:
            print(f"{'  ' * current_depth}List with {len(data)} items")
            if len(data) > 0:
                print(f"{'  ' * (current_depth + 1)}First item: {type(data[0]).__name__}")
                self.debug_json_structure(data[0], max_depth, current_depth + 1)
    
    def save_to_json(self, data, filename="commercial_rent.json"):
        """Save scraped data to JSON file"""
        # Ensure Zameen/Data directory exists
        data_dir = "Zameen/Data"
        if not os.path.exists(data_dir):
            os.makedirs(data_dir)
        
        filepath = os.path.join(data_dir, filename)
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            print(f"Data saved to {filepath}")
        except Exception as e:
            print(f"Error saving data: {e}")
    
    def run(self, use_multi_threading=True, max_workers=10):
        """Run the scraper for all cities"""
        print(f"Starting Zameen commercial rent scraper with multi-threading: {use_multi_threading}")
        
        if use_multi_threading:
            # Scrape all cities using multi-threading
            properties = self.scrape_all_cities_multi_threaded(max_workers)
        else:
            # Scrape cities sequentially
            city_data_list = self.read_city_data()
            properties = []
            for city_name, city_num in city_data_list:
                city_properties = self.scrape_city_pages(city_name, city_num)
                properties.extend(city_properties)
        
        if properties:
            # Save to JSON
            self.save_to_json(properties)
            print(f"Successfully scraped {len(properties)} properties from all cities")
        else:
            print("No properties found")
        
        return properties

def main():
    """Main function to run the scraper"""
    scraper = ZameenCommercialRentScraper()
    
    # Scrape all cities with multi-threading
    properties = scraper.run(use_multi_threading=True, max_workers=10)
    
    if properties:
        print(f"\nSample property data:")
        print(json.dumps(properties[0], indent=2))
        print(f"\nTotal properties scraped: {len(properties)}")
    else:
        print("No properties were scraped")

if __name__ == "__main__":
    main()


