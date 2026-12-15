      ******************************************************************        
      * Program     : COSGN00C.CBL
      * Application : CardDemo
      * Type        : CICS COBOL Program
      * Function    : Signon Screen for the CardDemo Application
      ******************************************************************
      * Copyright Amazon.com, Inc. or its affiliates.                   
      * All Rights Reserved.                                            
      *                                                                 
      * Licensed under the Apache License, Version 2.0 (the "License"). 
      * You may not use this file except in compliance with the License.
      * You may obtain a copy of the License at                         
      *                                                                 
      *    http://www.apache.org/licenses/LICENSE-2.0                   
      *                                                                 
      * Unless required by applicable law or agreed to in writing,      
      * software distributed under the License is distributed on an     
      * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,    
      * either express or implied. See the License for the specific     
      * language governing permissions and limitations under the License
      ****************************************************************** 
       IDENTIFICATION DIVISION.
       PROGRAM-ID. COSGN00C.
       AUTHOR.     AWS.

       ENVIRONMENT DIVISION.
       CONFIGURATION SECTION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT MOCK-FILE ASSIGN TO
              'MOCKDATA'
              ORGANIZATION IS LINE SEQUENTIAL
              FILE STATUS IS MOCK-FILE-STATUS.

       DATA DIVISION.
      *----------------------------------------------------------------*
      *                     WORKING STORAGE SECTION
      *----------------------------------------------------------------*
       FILE SECTION.
       FD MOCK-FILE.
       01 MOCK-FILE-RECORD     PIC X(80).

       WORKING-STORAGE SECTION.

      * SPECTER STUB: DFHAID (AID key values)
       01 DFHAID-CONSTANTS.
           05 DFHENTER        PIC X VALUE X'7D'.
           05 DFHCLEAR        PIC X VALUE X'6D'.
           05 DFHPA1          PIC X VALUE X'6C'.
           05 DFHPA2          PIC X VALUE X'6E'.
           05 DFHPA3          PIC X VALUE X'6B'.
           05 DFHPF1          PIC X VALUE X'F1'.
           05 DFHPF2          PIC X VALUE X'F2'.
           05 DFHPF3          PIC X VALUE X'F3'.
           05 DFHPF4          PIC X VALUE X'F4'.
           05 DFHPF5          PIC X VALUE X'F5'.
           05 DFHPF6          PIC X VALUE X'F6'.
           05 DFHPF7          PIC X VALUE X'F7'.
           05 DFHPF8          PIC X VALUE X'F8'.
           05 DFHPF9          PIC X VALUE X'F9'.
           05 DFHPF10         PIC X VALUE X'7A'.
           05 DFHPF11         PIC X VALUE X'7B'.
           05 DFHPF12         PIC X VALUE X'7C'.
           05 DFHPF13         PIC X VALUE X'C1'.
           05 DFHPF14         PIC X VALUE X'C2'.
           05 DFHPF15         PIC X VALUE X'C3'.
           05 DFHPF16         PIC X VALUE X'C4'.
           05 DFHPF17         PIC X VALUE X'C5'.
           05 DFHPF18         PIC X VALUE X'C6'.
           05 DFHPF19         PIC X VALUE X'C7'.
           05 DFHPF20         PIC X VALUE X'C8'.
           05 DFHPF21         PIC X VALUE X'C9'.
           05 DFHPF22         PIC X VALUE X'4A'.
           05 DFHPF23         PIC X VALUE X'4B'.
           05 DFHPF24         PIC X VALUE X'4C'.

      * SPECTER STUB: DFHBMSCA (BMS attributes)
       01 DFHBMSCA-CONSTANTS.
           05 DFHBMPRO        PIC X VALUE X'F0'.
           05 DFHBMUNP        PIC X VALUE X'C0'.
           05 DFHBMUNN        PIC X VALUE X'D0'.
           05 DFHBMPRF        PIC X VALUE X'61'.
           05 DFHBMASF        PIC X VALUE X'C1'.
           05 DFHBMASK        PIC X VALUE X'F0'.
           05 DFHBMFSE        PIC X VALUE X'C8'.
           05 DFHRED          PIC X VALUE X'F2'.
           05 DFHBLUE         PIC X VALUE X'F4'.
           05 DFHGREEN        PIC X VALUE X'F5'.
           05 DFHWHITE        PIC X VALUE X'F7'.
           05 DFHYELLO        PIC X VALUE X'F6'.
           05 DFHTURQ         PIC X VALUE X'F1'.
           05 DFHPINK         PIC X VALUE X'F3'.
           05 DFHDFCOL        PIC X VALUE X'00'.
           05 DFHNEUTR        PIC X VALUE X'00'.
           05 DFHBMDAR        PIC X VALUE X'0C'.
           05 DFHBMBRY        PIC X VALUE X'F0'.

      * SPECTER STUB: EIB (Execute Interface Block)
       01 DFHEIBLK.
           05 EIBTIME         PIC S9(7) COMP-3 VALUE 0.
           05 EIBDATE         PIC S9(7) COMP-3 VALUE 0.
           05 EIBTRNID        PIC X(4) VALUE SPACES.
           05 EIBTASKN        PIC S9(7) COMP-3 VALUE 0.
           05 EIBTRMID        PIC X(4) VALUE SPACES.
           05 EIBCPOSN        PIC S9(4) COMP VALUE 0.
           05 EIBCALEN        PIC S9(4) COMP VALUE 100.
           05 EIBAID          PIC X VALUE X'7D'.
           05 EIBFN           PIC X(2) VALUE SPACES.
           05 EIBRCODE        PIC X(6) VALUE SPACES.
           05 EIBDS           PIC X(8) VALUE SPACES.
           05 EIBREQID        PIC X(8) VALUE SPACES.
           05 EIBRSRCE        PIC X(8) VALUE SPACES.
           05 EIBSYNC         PIC X VALUE SPACES.
           05 EIBFREE         PIC X VALUE SPACES.
           05 EIBRECV         PIC X VALUE SPACES.
           05 EIBSIG          PIC X VALUE SPACES.
           05 EIBCONF         PIC X VALUE SPACES.
           05 EIBERR          PIC X VALUE SPACES.
           05 EIBERRCD        PIC X(4) VALUE SPACES.
           05 EIBSYNRB        PIC X VALUE SPACES.
           05 EIBNODAT        PIC X VALUE SPACES.
           05 EIBRESP         PIC S9(8) COMP VALUE 0.
           05 EIBRESP2        PIC S9(8) COMP VALUE 0.

      * SPECTER MOCK INFRASTRUCTURE
       01 MOCK-RECORD.
           05 MOCK-OP-KEY        PIC X(30).
           05 MOCK-ALPHA-STATUS  PIC X(20).
           05 MOCK-NUM-STATUS    PIC S9(09).
           05 MOCK-FILLER        PIC X(21).
       01 MOCK-PENDING-RECORD.
           05 MOCK-PENDING-OP-KEY       PIC X(30).
           05 MOCK-PENDING-ALPHA-STATUS PIC X(20).
           05 MOCK-PENDING-NUM-STATUS   PIC S9(09).
           05 MOCK-PENDING-FILLER       PIC X(21).
       01 MOCK-PENDING-FLAG     PIC X VALUE 'N'.
       01 MOCK-EOF-FLAG         PIC X VALUE 'N'.
       01 MOCK-FILE-STATUS      PIC XX VALUE '00'.
      * SPECTER: consecutive SQL-FETCH counter for cursor
      *         loop termination (auto-set SQLCODE=100
      *         after threshold to break infinite loops).
       01 SPECTER-FETCH-CTR     PIC 9(04) COMP VALUE 0.

      * SPECTER COMMON STUBS
       01 DIBSTAT               PIC X(02) VALUE SPACES.
       01 SQLCODE               PIC S9(09) COMP VALUE 0.


       01 WS-VARIABLES.
         05 WS-PGMNAME                 PIC X(08) VALUE 'COSGN00C'.
         05 WS-TRANID                  PIC X(04) VALUE 'CC00'.
         05 WS-MESSAGE                 PIC X(80) VALUE SPACES.
         05 WS-USRSEC-FILE             PIC X(08) VALUE 'USRSEC  '.
         05 WS-ERR-FLG                 PIC X(01) VALUE 'N'.
           88 ERR-FLG-ON                         VALUE 'Y'.
           88 ERR-FLG-OFF                        VALUE 'N'.
         05 WS-RESP-CD                 PIC S9(09) COMP VALUE ZEROS.
         05 WS-REAS-CD                 PIC S9(09) COMP VALUE ZEROS.
         05 WS-USER-ID                 PIC X(08).
         05 WS-USER-PWD                PIC X(08).

      * SPECTER: COPY COCOM01Y inlined from COCOM01Y.cpy
      *
      * Communication area for CardDemo application programs
      *
      * Copyright Amazon.com, Inc. or its affiliates.                   
      * All Rights Reserved.                                            
      *
      * Licensed under the Apache License, Version 2.0 (the "License"). 
      * You may not use this file except in compliance with the License.
      * You may obtain a copy of the License at                         
      *
      *    http://www.apache.org/licenses/LICENSE-2.0                   
      *
      * Unless required by applicable law or agreed to in writing,      
      * software distributed under the License is distributed on an     
      * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,    
      * either express or implied. See the License for the specific     
      * language governing permissions and limitations under the License
      *
       01 CARDDEMO-COMMAREA.
           05 CDEMO-GENERAL-INFO.
           10 CDEMO-FROM-TRANID             PIC X(04).
           10 CDEMO-FROM-PROGRAM            PIC X(08).
           10 CDEMO-TO-TRANID               PIC X(04).
           10 CDEMO-TO-PROGRAM              PIC X(08).
           10 CDEMO-USER-ID                 PIC X(08).
           10 CDEMO-USER-TYPE               PIC X(01).
       88 CDEMO-USRTYP-ADMIN         VALUE 'A'.
       88 CDEMO-USRTYP-USER          VALUE 'U'.
           10 CDEMO-PGM-CONTEXT             PIC 9(01).
       88 CDEMO-PGM-ENTER            VALUE 0.
       88 CDEMO-PGM-REENTER          VALUE 1.
           05 CDEMO-CUSTOMER-INFO.
           10 CDEMO-CUST-ID                 PIC 9(09).
           10 CDEMO-CUST-FNAME              PIC X(25).
           10 CDEMO-CUST-MNAME              PIC X(25).
           10 CDEMO-CUST-LNAME              PIC X(25).
           05 CDEMO-ACCOUNT-INFO.
           10 CDEMO-ACCT-ID                 PIC 9(11).
           10 CDEMO-ACCT-STATUS             PIC X(01).
           05 CDEMO-CARD-INFO.
           10 CDEMO-CARD-NUM                PIC 9(16).
           05 CDEMO-MORE-INFO.
           10 CDEMO-LAST-MAP               PIC X(7).
           10 CDEMO-LAST-MAPSET            PIC X(7).
      *
      * Ver: CardDemo_v1.0-15-g27d6c6f-68 Date: 2022-07-19 23:15:57 CDT
      *

      * SPECTER: COPY COSGN00 inlined from COSGN00.cpy
      *
      * Copyright Amazon.com, Inc. or its affiliates.                   
      * All Rights Reserved.                                            
      *
      * Licensed under the Apache License, Version 2.0 (the "License"). 
      * You may not use this file except in compliance with the License.
      * You may obtain a copy of the License at                         
      *
      *    http://www.apache.org/licenses/LICENSE-2.0                   
      *
      * Unless required by applicable law or agreed to in writing,      
      * software distributed under the License is distributed on an     
      * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,    
      * either express or implied. See the License for the specific     
      * language governing permissions and limitations under the License
      *
       01 COSGN0AI.
           02 FILLER PIC X(12).
           02 TRNNAMEL    COMP  PIC  S9(4).
           02 TRNNAMEF    PICTURE X.
           02 FILLER REDEFINES TRNNAMEF.
           03 TRNNAMEA    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 TRNNAMEI  PIC X(4).
           02 TITLE01L    COMP  PIC  S9(4).
           02 TITLE01F    PICTURE X.
           02 FILLER REDEFINES TITLE01F.
           03 TITLE01A    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 TITLE01I  PIC X(40).
           02 CURDATEL    COMP  PIC  S9(4).
           02 CURDATEF    PICTURE X.
           02 FILLER REDEFINES CURDATEF.
           03 CURDATEA    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 CURDATEI  PIC X(8).
           02 PGMNAMEL    COMP  PIC  S9(4).
           02 PGMNAMEF    PICTURE X.
           02 FILLER REDEFINES PGMNAMEF.
           03 PGMNAMEA    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 PGMNAMEI  PIC X(8).
           02 TITLE02L    COMP  PIC  S9(4).
           02 TITLE02F    PICTURE X.
           02 FILLER REDEFINES TITLE02F.
           03 TITLE02A    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 TITLE02I  PIC X(40).
           02 CURTIMEL    COMP  PIC  S9(4).
           02 CURTIMEF    PICTURE X.
           02 FILLER REDEFINES CURTIMEF.
           03 CURTIMEA    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 CURTIMEI  PIC X(9).
           02 APPLIDL    COMP  PIC  S9(4).
           02 APPLIDF    PICTURE X.
           02 FILLER REDEFINES APPLIDF.
           03 APPLIDA    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 APPLIDI  PIC X(8).
           02 SYSIDL    COMP  PIC  S9(4).
           02 SYSIDF    PICTURE X.
           02 FILLER REDEFINES SYSIDF.
           03 SYSIDA    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 SYSIDI  PIC X(8).
           02 USERIDL    COMP  PIC  S9(4).
           02 USERIDF    PICTURE X.
           02 FILLER REDEFINES USERIDF.
           03 USERIDA    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 USERIDI  PIC X(8).
           02 PASSWDL    COMP  PIC  S9(4).
           02 PASSWDF    PICTURE X.
           02 FILLER REDEFINES PASSWDF.
           03 PASSWDA    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 PASSWDI  PIC X(8).
           02 ERRMSGL    COMP  PIC  S9(4).
           02 ERRMSGF    PICTURE X.
           02 FILLER REDEFINES ERRMSGF.
           03 ERRMSGA    PICTURE X.
           02 FILLER   PICTURE X(4).
           02 ERRMSGI  PIC X(78).
       01 COSGN0AO REDEFINES COSGN0AI.
           02 FILLER PIC X(12).
           02 FILLER PICTURE X(3).
           02 TRNNAMEC    PICTURE X.
           02 TRNNAMEP    PICTURE X.
           02 TRNNAMEH    PICTURE X.
           02 TRNNAMEV    PICTURE X.
           02 TRNNAMEO  PIC X(4).
           02 FILLER PICTURE X(3).
           02 TITLE01C    PICTURE X.
           02 TITLE01P    PICTURE X.
           02 TITLE01H    PICTURE X.
           02 TITLE01V    PICTURE X.
           02 TITLE01O  PIC X(40).
           02 FILLER PICTURE X(3).
           02 CURDATEC    PICTURE X.
           02 CURDATEP    PICTURE X.
           02 CURDATEH    PICTURE X.
           02 CURDATEV    PICTURE X.
           02 CURDATEO  PIC X(8).
           02 FILLER PICTURE X(3).
           02 PGMNAMEC    PICTURE X.
           02 PGMNAMEP    PICTURE X.
           02 PGMNAMEH    PICTURE X.
           02 PGMNAMEV    PICTURE X.
           02 PGMNAMEO  PIC X(8).
           02 FILLER PICTURE X(3).
           02 TITLE02C    PICTURE X.
           02 TITLE02P    PICTURE X.
           02 TITLE02H    PICTURE X.
           02 TITLE02V    PICTURE X.
           02 TITLE02O  PIC X(40).
           02 FILLER PICTURE X(3).
           02 CURTIMEC    PICTURE X.
           02 CURTIMEP    PICTURE X.
           02 CURTIMEH    PICTURE X.
           02 CURTIMEV    PICTURE X.
           02 CURTIMEO  PIC X(9).
           02 FILLER PICTURE X(3).
           02 APPLIDC    PICTURE X.
           02 APPLIDP    PICTURE X.
           02 APPLIDH    PICTURE X.
           02 APPLIDV    PICTURE X.
           02 APPLIDO  PIC X(8).
           02 FILLER PICTURE X(3).
           02 SYSIDC    PICTURE X.
           02 SYSIDP    PICTURE X.
           02 SYSIDH    PICTURE X.
           02 SYSIDV    PICTURE X.
           02 SYSIDO  PIC X(8).
           02 FILLER PICTURE X(3).
           02 USERIDC    PICTURE X.
           02 USERIDP    PICTURE X.
           02 USERIDH    PICTURE X.
           02 USERIDV    PICTURE X.
           02 USERIDO  PIC X(8).
           02 FILLER PICTURE X(3).
           02 PASSWDC    PICTURE X.
           02 PASSWDP    PICTURE X.
           02 PASSWDH    PICTURE X.
           02 PASSWDV    PICTURE X.
           02 PASSWDO  PIC X(8).
           02 FILLER PICTURE X(3).
           02 ERRMSGC    PICTURE X.
           02 ERRMSGP    PICTURE X.
           02 ERRMSGH    PICTURE X.
           02 ERRMSGV    PICTURE X.
           02 ERRMSGO  PIC X(78).

      * SPECTER: COPY COTTL01Y inlined from COTTL01Y.cpy
      *
      * Copyright Amazon.com, Inc. or its affiliates.                   
      * All Rights Reserved.                                            
      *
      * Licensed under the Apache License, Version 2.0 (the "License"). 
      * You may not use this file except in compliance with the License.
      * You may obtain a copy of the License at                         
      *
      *    http://www.apache.org/licenses/LICENSE-2.0                   
      *
      * Unless required by applicable law or agreed to in writing,      
      * software distributed under the License is distributed on an     
      * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,    
      * either express or implied. See the License for the specific     
      * language governing permissions and limitations under the License
      *
       01 CCDA-SCREEN-TITLE.
           05 CCDA-TITLE01    PIC X(40) VALUE
            '      AWS Mainframe Modernization       '.
           05 CCDA-TITLE02    PIC X(40) VALUE
      *     '  Credit Card Demo Application (CCDA)   '.
            '              CardDemo                  '.
           05 CCDA-THANK-YOU  PIC X(40) VALUE
            'Thank you for using CCDA application... '.
      *
      * Ver: CardDemo_v1.0-15-g27d6c6f-68 Date: 2022-07-19 23:15:58 CDT
      *
      * SPECTER: COPY CSDAT01Y inlined from CSDAT01Y.cpy
      *
      * Copyright Amazon.com, Inc. or its affiliates.                   
      * All Rights Reserved.                                            
      *
      * Licensed under the Apache License, Version 2.0 (the "License"). 
      * You may not use this file except in compliance with the License.
      * You may obtain a copy of the License at                         
      *
      *    http://www.apache.org/licenses/LICENSE-2.0                   
      *
      * Unless required by applicable law or agreed to in writing,      
      * software distributed under the License is distributed on an     
      * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,    
      * either express or implied. See the License for the specific     
      * language governing permissions and limitations under the License
      *
       01 WS-DATE-TIME.
           05 WS-CURDATE-DATA.
           10 WS-CURDATE.
           15 WS-CURDATE-YEAR         PIC 9(04).
           15 WS-CURDATE-MONTH        PIC 9(02).
           15 WS-CURDATE-DAY          PIC 9(02).
           10 WS-CURDATE-N REDEFINES WS-CURDATE PIC 9(08).
           10 WS-CURTIME.
           15 WS-CURTIME-HOURS        PIC 9(02).
           15 WS-CURTIME-MINUTE       PIC 9(02).
           15 WS-CURTIME-SECOND       PIC 9(02).
           15 WS-CURTIME-MILSEC       PIC 9(02).
           10 WS-CURTIME-N REDEFINES WS-CURTIME PIC 9(08).
           05 WS-CURDATE-MM-DD-YY.
           10 WS-CURDATE-MM             PIC 9(02).
           10 FILLER                    PIC X(01) VALUE '/'.
           10 WS-CURDATE-DD             PIC 9(02).
           10 FILLER                    PIC X(01) VALUE '/'.
           10 WS-CURDATE-YY             PIC 9(02).
           05 WS-CURTIME-HH-MM-SS.
           10 WS-CURTIME-HH             PIC 9(02).
           10 FILLER                    PIC X(01) VALUE ':'.
           10 WS-CURTIME-MM             PIC 9(02).
           10 FILLER                    PIC X(01) VALUE ':'.
           10 WS-CURTIME-SS             PIC 9(02).
           05 WS-TIMESTAMP.
           10 WS-TIMESTAMP-DT-YYYY      PIC 9(04).
           10 FILLER                    PIC X(01) VALUE '-'.
           10 WS-TIMESTAMP-DT-MM        PIC 9(02).
           10 FILLER                    PIC X(01) VALUE '-'.
           10 WS-TIMESTAMP-DT-DD        PIC 9(02).
           10 FILLER                    PIC X(01) VALUE ' '.
           10 WS-TIMESTAMP-TM-HH        PIC 9(02).
           10 FILLER                    PIC X(01) VALUE ':'.
           10 WS-TIMESTAMP-TM-MM        PIC 9(02).
           10 FILLER                    PIC X(01) VALUE ':'.
           10 WS-TIMESTAMP-TM-SS        PIC 9(02).
           10 FILLER                    PIC X(01) VALUE '.'.
           10 WS-TIMESTAMP-TM-MS6       PIC 9(06).
      *
      * Ver: CardDemo_v1.0-15-g27d6c6f-68 Date: 2022-07-19 23:15:58 CDT
      *
      * SPECTER: COPY CSMSG01Y inlined from CSMSG01Y.cpy
      *
      * Copyright Amazon.com, Inc. or its affiliates.                   
      * All Rights Reserved.                                            
      *
      * Licensed under the Apache License, Version 2.0 (the "License"). 
      * You may not use this file except in compliance with the License.
      * You may obtain a copy of the License at                         
      *
      *    http://www.apache.org/licenses/LICENSE-2.0                   
      *
      * Unless required by applicable law or agreed to in writing,      
      * software distributed under the License is distributed on an     
      * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,    
      * either express or implied. See the License for the specific     
      * language governing permissions and limitations under the License
      *
       01 CCDA-COMMON-MESSAGES.
           05 CCDA-MSG-THANK-YOU         PIC X(50) VALUE
              'Thank you for using CardDemo application...      '.
           05 CCDA-MSG-INVALID-KEY       PIC X(50) VALUE
              'Invalid key pressed. Please see below...         '.
      *
      * Ver: CardDemo_v1.0-15-g27d6c6f-68 Date: 2022-07-19 23:15:58 CDT
      *
      * SPECTER: COPY CSUSR01Y inlined from CSUSR01Y.cpy
      *
      * Copyright Amazon.com, Inc. or its affiliates.                   
      * All Rights Reserved.                                            
      *
      * Licensed under the Apache License, Version 2.0 (the "License"). 
      * You may not use this file except in compliance with the License.
      * You may obtain a copy of the License at                         
      *
      *    http://www.apache.org/licenses/LICENSE-2.0                   
      *
      * Unless required by applicable law or agreed to in writing,      
      * software distributed under the License is distributed on an     
      * "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,    
      * either express or implied. See the License for the specific     
      * language governing permissions and limitations under the License
      *
       01 SEC-USER-DATA.
           05 SEC-USR-ID                 PIC X(08).
           05 SEC-USR-FNAME              PIC X(20).
           05 SEC-USR-LNAME              PIC X(20).
           05 SEC-USR-PWD                PIC X(08).
           05 SEC-USR-TYPE               PIC X(01).
           05 SEC-USR-FILLER             PIC X(23).
      *
      * Ver: CardDemo_v1.0-15-g27d6c6f-68 Date: 2022-07-19 23:15:59 CDT
      *

      * SPECTER: COPY DFHAID (not found)
      * SPECTER: COPY DFHBMSCA (not found)
      * SPECTER: COPY DFHATTR (not found)

      *----------------------------------------------------------------*
      *                        LINKAGE SECTION
      *----------------------------------------------------------------*
       01  COADM01C PIC X(256).
       01  COMEN01C PIC X(256).
       01  DFHCOMMAREA.
         05  LK-COMMAREA                           PIC X(01)
             OCCURS 1 TO 32767 TIMES DEPENDING ON EIBCALEN.
      *LINKAGE SECTION.
      *01  DFHCOMMAREA.
      *  05  LK-COMMAREA                           PIC X(01)
      *      OCCURS 1 TO 32767 TIMES DEPENDING ON EIBCALEN.

      *----------------------------------------------------------------*
      *                      PROCEDURE DIVISION
      *----------------------------------------------------------------*
       PROCEDURE DIVISION.
           OPEN INPUT MOCK-FILE.
           PERFORM SPECTER-READ-INIT-VARS.
       MAIN-PARA.
           DISPLAY 'SPECTER-TRACE:MAIN-PARA'.

           SET ERR-FLG-OFF TO TRUE

           MOVE SPACES TO WS-MESSAGE
                          ERRMSGO OF COSGN0AO

           IF EIBCALEN = 0
           DISPLAY '@@B:1:T'
               MOVE LOW-VALUES TO COSGN0AO
               MOVE -1       TO USERIDL OF COSGN0AI
           DISPLAY 'SPECTER-CALL:FROM=MAIN-PARA:TO=SEND-SIGNON-SCREEN'
               PERFORM SEND-SIGNON-SCREEN
           ELSE
           DISPLAY '@@B:1:F'
               EVALUATE EIBAID
                   WHEN DFHENTER
           DISPLAY '@@B:2:W1'
           DISPLAY 'SPECTER-CALL:FROM=MAIN-PARA:TO=PROCESS-ENTER-KEY'
                       PERFORM PROCESS-ENTER-KEY
                   WHEN DFHPF3
           DISPLAY '@@B:2:W2'
                       MOVE CCDA-MSG-THANK-YOU        TO WS-MESSAGE
           DISPLAY 'SPECTER-CALL:FROM=MAIN-PARA:TO=SEND-PLAIN-TEXT'
                       PERFORM SEND-PLAIN-TEXT
                   WHEN OTHER
           DISPLAY '@@B:2:WO'
                       MOVE 'Y'                       TO WS-ERR-FLG
                       MOVE CCDA-MSG-INVALID-KEY      TO WS-MESSAGE
           DISPLAY 'SPECTER-CALL:FROM=MAIN-PARA:TO=SEND-SIGNON-SCREEN'
                       PERFORM SEND-SIGNON-SCREEN
               END-EVALUATE
           END-IF.

      *    EXEC CICS RETURN
      *              TRANSID (WS-TRANID)
      *              COMMAREA (CARDDEMO-COMMAREA)
      *              LENGTH(LENGTH OF CARDDEMO-COMMAREA)
      *    END-EXEC.
           DISPLAY 'SPECTER-MOCK:CICS-RETURN'
           DISPLAY 'SPECTER-CALL:FROM=MAIN-PARA:TO=SPECTER-NEXT-MOCK-R'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:3:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:3:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=MAIN-PARA:TO=SPECTER-APPLY-MOCK-'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           CONTINUE.


      *----------------------------------------------------------------*
      *                      PROCESS-ENTER-KEY
      *----------------------------------------------------------------*
       PROCESS-ENTER-KEY.
           DISPLAY 'SPECTER-TRACE:PROCESS-ENTER-KEY'.

      *    EXEC CICS RECEIVE
      *              MAP('COSGN0A')
      *              MAPSET('COSGN00')
      *              RESP(WS-RESP-CD)
      *              RESP2(WS-REAS-CD)
      *    END-EXEC.
           DISPLAY 'SPECTER-MOCK:CICS-RECEIVE'
           DISPLAY 'SPECTER-CALL:FROM=PROCESS-ENTER-KEY:TO=SPECTER-NEX'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:4:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:4:F'
           END-IF
           MOVE MOCK-ALPHA-STATUS(1:1) TO EIBAID
           MOVE MOCK-NUM-STATUS TO WS-RESP-CD
           MOVE 0 TO WS-REAS-CD
           DISPLAY 'SPECTER-CALL:FROM=PROCESS-ENTER-KEY:TO=SPECTER-APP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD.

           EVALUATE TRUE
               WHEN USERIDI OF COSGN0AI = SPACES OR LOW-VALUES
           DISPLAY '@@B:5:W1'
                   MOVE 'Y'      TO WS-ERR-FLG
                   MOVE 'Please enter User ID ...' TO WS-MESSAGE
                   MOVE -1       TO USERIDL OF COSGN0AI
           DISPLAY 'SPECTER-CALL:FROM=PROCESS-ENTER-KEY:TO=SEND-SIGNON'
                   PERFORM SEND-SIGNON-SCREEN
               WHEN PASSWDI OF COSGN0AI = SPACES OR LOW-VALUES
           DISPLAY '@@B:5:W2'
                   MOVE 'Y'      TO WS-ERR-FLG
                   MOVE 'Please enter Password ...' TO WS-MESSAGE
                   MOVE -1       TO PASSWDL OF COSGN0AI
           DISPLAY 'SPECTER-CALL:FROM=PROCESS-ENTER-KEY:TO=SEND-SIGNON'
                   PERFORM SEND-SIGNON-SCREEN
               WHEN OTHER
           DISPLAY '@@B:5:WO'
                   CONTINUE
           END-EVALUATE.

           MOVE FUNCTION UPPER-CASE(USERIDI OF COSGN0AI) TO
                           WS-USER-ID
                           CDEMO-USER-ID
           MOVE FUNCTION UPPER-CASE(PASSWDI OF COSGN0AI) TO
                           WS-USER-PWD

           IF NOT ERR-FLG-ON
           DISPLAY '@@B:6:T'
           DISPLAY 'SPECTER-CALL:FROM=PROCESS-ENTER-KEY:TO=READ-USER-S'
               PERFORM READ-USER-SEC-FILE
           ELSE
           DISPLAY '@@B:6:F'
           END-IF.

      *----------------------------------------------------------------*
      *                      SEND-SIGNON-SCREEN
      *----------------------------------------------------------------*
       SEND-SIGNON-SCREEN.
           DISPLAY 'SPECTER-TRACE:SEND-SIGNON-SCREEN'.

           DISPLAY 'SPECTER-CALL:FROM=SEND-SIGNON-SCREEN:TO=POPULATE-H'
           PERFORM POPULATE-HEADER-INFO

           MOVE WS-MESSAGE TO ERRMSGO OF COSGN0AO

      *    EXEC CICS SEND
      *              MAP('COSGN0A')
      *              MAPSET('COSGN00')
      *              FROM(COSGN0AO)
      *              ERASE
      *              CURSOR
      *    END-EXEC.
           DISPLAY 'SPECTER-MOCK:CICS-SEND'
           DISPLAY 'SPECTER-CALL:FROM=SEND-SIGNON-SCREEN:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:7:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:7:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=SEND-SIGNON-SCREEN:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD.

      *----------------------------------------------------------------*
      *                      SEND-PLAIN-TEXT
      *----------------------------------------------------------------*
       SEND-PLAIN-TEXT.
           DISPLAY 'SPECTER-TRACE:SEND-PLAIN-TEXT'.

      *    EXEC CICS SEND TEXT
      *              FROM(WS-MESSAGE)
      *              LENGTH(LENGTH OF WS-MESSAGE)
      *              ERASE
      *              FREEKB
      *    END-EXEC.
           DISPLAY 'SPECTER-MOCK:CICS-SEND'
           DISPLAY 'SPECTER-CALL:FROM=SEND-PLAIN-TEXT:TO=SPECTER-NEXT-'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:8:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:8:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=SEND-PLAIN-TEXT:TO=SPECTER-APPLY'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD.

      *    EXEC CICS RETURN
      *    END-EXEC.
           DISPLAY 'SPECTER-MOCK:CICS-RETURN'
           DISPLAY 'SPECTER-CALL:FROM=SEND-PLAIN-TEXT:TO=SPECTER-NEXT-'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:9:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:9:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=SEND-PLAIN-TEXT:TO=SPECTER-APPLY'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           CONTINUE.

      *----------------------------------------------------------------*
      *                      POPULATE-HEADER-INFO
      *----------------------------------------------------------------*
       POPULATE-HEADER-INFO.
           DISPLAY 'SPECTER-TRACE:POPULATE-HEADER-INFO'.

           MOVE FUNCTION CURRENT-DATE  TO WS-CURDATE-DATA

           MOVE CCDA-TITLE01           TO TITLE01O OF COSGN0AO
           MOVE CCDA-TITLE02           TO TITLE02O OF COSGN0AO
           MOVE WS-TRANID              TO TRNNAMEO OF COSGN0AO
           MOVE WS-PGMNAME             TO PGMNAMEO OF COSGN0AO

           MOVE WS-CURDATE-MONTH       TO WS-CURDATE-MM
           MOVE WS-CURDATE-DAY         TO WS-CURDATE-DD
           MOVE WS-CURDATE-YEAR(3:2)   TO WS-CURDATE-YY

           MOVE WS-CURDATE-MM-DD-YY    TO CURDATEO OF COSGN0AO

           MOVE WS-CURTIME-HOURS       TO WS-CURTIME-HH
           MOVE WS-CURTIME-MINUTE      TO WS-CURTIME-MM
           MOVE WS-CURTIME-SECOND      TO WS-CURTIME-SS

           MOVE WS-CURTIME-HH-MM-SS    TO CURTIMEO OF COSGN0AO

      *    EXEC CICS ASSIGN
      *        APPLID(APPLIDO OF COSGN0AO)
      *    END-EXEC
           DISPLAY 'SPECTER-MOCK:CICS'
           DISPLAY 'SPECTER-CALL:FROM=POPULATE-HEADER-INFO:TO=SPECTER-'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:10:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:10:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=POPULATE-HEADER-INFO:TO=SPECTER-'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD

      *    EXEC CICS ASSIGN
      *        SYSID(SYSIDO OF COSGN0AO)
      *    END-EXEC.
           DISPLAY 'SPECTER-MOCK:CICS'
           DISPLAY 'SPECTER-CALL:FROM=POPULATE-HEADER-INFO:TO=SPECTER-'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:11:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:11:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=POPULATE-HEADER-INFO:TO=SPECTER-'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD.

      *----------------------------------------------------------------*
      *                      READ-USER-SEC-FILE
      *----------------------------------------------------------------*
       READ-USER-SEC-FILE.
           DISPLAY 'SPECTER-TRACE:READ-USER-SEC-FILE'.

      *    EXEC CICS READ
      *         DATASET   (WS-USRSEC-FILE)
      *         INTO      (SEC-USER-DATA)
      *         LENGTH    (LENGTH OF SEC-USER-DATA)
      *         RIDFLD    (WS-USER-ID)
      *         KEYLENGTH (LENGTH OF WS-USER-ID)
      *         RESP      (WS-RESP-CD)
      *         RESP2     (WS-REAS-CD)
      *    END-EXEC.
           DISPLAY 'SPECTER-MOCK:CICS-READ'
           DISPLAY 'SPECTER-CALL:FROM=READ-USER-SEC-FILE:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:12:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:12:F'
           END-IF
           MOVE MOCK-NUM-STATUS TO WS-RESP-CD
           MOVE 0 TO WS-REAS-CD
           DISPLAY 'SPECTER-CALL:FROM=READ-USER-SEC-FILE:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD.

           EVALUATE WS-RESP-CD
               WHEN 0
           DISPLAY '@@B:13:W1'
                   IF SEC-USR-PWD = WS-USER-PWD
           DISPLAY '@@B:14:T'
                       MOVE WS-TRANID    TO CDEMO-FROM-TRANID
                       MOVE WS-PGMNAME   TO CDEMO-FROM-PROGRAM
                       MOVE WS-USER-ID   TO CDEMO-USER-ID
                       MOVE SEC-USR-TYPE TO CDEMO-USER-TYPE
                       MOVE ZEROS        TO CDEMO-PGM-CONTEXT

                       IF CDEMO-USRTYP-ADMIN
      *                     EXEC CICS XCTL
      *                       PROGRAM ('COADM01C')
      *                       COMMAREA(CARDDEMO-COMMAREA)
      *                     END-EXEC
           DISPLAY '@@B:15:T'
           DISPLAY 'SPECTER-MOCK:CICS-XCTL:'COADM01C''
           DISPLAY 'SPECTER-CALL:FROM=READ-USER-SEC-FILE:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:16:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:16:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=READ-USER-SEC-FILE:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           CONTINUE
                       ELSE
           DISPLAY '@@B:15:F'
      *                     EXEC CICS XCTL
      *                       PROGRAM ('COMEN01C')
      *                       COMMAREA(CARDDEMO-COMMAREA)
      *                     END-EXEC
           DISPLAY 'SPECTER-MOCK:CICS-XCTL:'COMEN01C''
           DISPLAY 'SPECTER-CALL:FROM=READ-USER-SEC-FILE:TO=SPECTER-NE'
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:17:T'
              MOVE '00' TO MOCK-ALPHA-STATUS
              MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:17:F'
           END-IF
           DISPLAY 'SPECTER-CALL:FROM=READ-USER-SEC-FILE:TO=SPECTER-AP'
           PERFORM SPECTER-APPLY-MOCK-PAYLOAD
           CONTINUE
                       END-IF
                   ELSE
           DISPLAY '@@B:14:F'
                       MOVE 'Wrong Password. Try again ...' TO
                                                          WS-MESSAGE
                       MOVE -1       TO PASSWDL OF COSGN0AI
           DISPLAY 'SPECTER-CALL:FROM=READ-USER-SEC-FILE:TO=SEND-SIGNO'
                       PERFORM SEND-SIGNON-SCREEN
                   END-IF
               WHEN 13
           DISPLAY '@@B:13:W2'
                   MOVE 'Y'      TO WS-ERR-FLG
                   MOVE 'User not found. Try again ...' TO WS-MESSAGE
                   MOVE -1       TO USERIDL OF COSGN0AI
           DISPLAY 'SPECTER-CALL:FROM=READ-USER-SEC-FILE:TO=SEND-SIGNO'
                   PERFORM SEND-SIGNON-SCREEN
               WHEN OTHER
           DISPLAY '@@B:13:WO'
                   MOVE 'Y'      TO WS-ERR-FLG
                   MOVE 'Unable to verify the User ...' TO WS-MESSAGE
                   MOVE -1       TO USERIDL OF COSGN0AI
           DISPLAY 'SPECTER-CALL:FROM=READ-USER-SEC-FILE:TO=SEND-SIGNO'
                   PERFORM SEND-SIGNON-SCREEN
           END-EVALUATE.

      * SPECTER: exit paragraph for CICS RETURN/XCTL
       SPECTER-EXIT-PARA.
           CLOSE MOCK-FILE
           STOP RUN.

      * SPECTER: read init records from mock file
       SPECTER-READ-INIT-VARS.
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:18:T'
              GO TO SPECTER-INIT-DONE
           ELSE
           DISPLAY '@@B:18:F'
           END-IF
           IF MOCK-OP-KEY(1:5) = 'INIT:'
           DISPLAY '@@B:19:T'
             EVALUATE MOCK-OP-KEY(6:25)
               WHEN 'EIBAID                   '
           DISPLAY '@@B:20:W1'
                 MOVE MOCK-ALPHA-STATUS TO EIBAID
               WHEN 'EIBCALEN                 '
           DISPLAY '@@B:20:W2'
                 MOVE MOCK-ALPHA-STATUS TO EIBCALEN
               WHEN 'WS-ERR-FLG               '
           DISPLAY '@@B:20:W3'
                 MOVE MOCK-ALPHA-STATUS TO WS-ERR-FLG
               WHEN 'WS-RESP-CD               '
           DISPLAY '@@B:20:W4'
                 MOVE MOCK-ALPHA-STATUS TO WS-RESP-CD
               WHEN 'WS-REAS-CD               '
           DISPLAY '@@B:20:W5'
                 MOVE MOCK-ALPHA-STATUS TO WS-REAS-CD
               WHEN 'WS-USER-ID               '
           DISPLAY '@@B:20:W6'
                 MOVE MOCK-ALPHA-STATUS TO WS-USER-ID
               WHEN 'WS-USER-PWD              '
           DISPLAY '@@B:20:W7'
                 MOVE MOCK-ALPHA-STATUS TO WS-USER-PWD
               WHEN 'WS-MESSAGE               '
           DISPLAY '@@B:20:W8'
                 MOVE MOCK-ALPHA-STATUS TO WS-MESSAGE
               WHEN 'USERIDI                  '
           DISPLAY '@@B:20:W9'
                 MOVE MOCK-ALPHA-STATUS TO USERIDI
               WHEN 'PASSWDI                  '
           DISPLAY '@@B:20:W10'
                 MOVE MOCK-ALPHA-STATUS TO PASSWDI
               WHEN 'USERIDL                  '
           DISPLAY '@@B:20:W11'
                 MOVE MOCK-ALPHA-STATUS TO USERIDL
               WHEN 'PASSWDL                  '
           DISPLAY '@@B:20:W12'
                 MOVE MOCK-ALPHA-STATUS TO PASSWDL
               WHEN 'SEC-USR-PWD              '
           DISPLAY '@@B:20:W13'
                 MOVE MOCK-ALPHA-STATUS TO SEC-USR-PWD
               WHEN 'SEC-USR-TYPE             '
           DISPLAY '@@B:20:W14'
                 MOVE MOCK-ALPHA-STATUS TO SEC-USR-TYPE
               WHEN 'SEC-USR-ID               '
           DISPLAY '@@B:20:W15'
                 MOVE MOCK-ALPHA-STATUS TO SEC-USR-ID
               WHEN 'CDEMO-USER-ID            '
           DISPLAY '@@B:20:W16'
                 MOVE MOCK-ALPHA-STATUS TO CDEMO-USER-ID
               WHEN 'CDEMO-USER-TYPE          '
           DISPLAY '@@B:20:W17'
                 MOVE MOCK-ALPHA-STATUS TO CDEMO-USER-TYPE
               WHEN 'CDEMO-FROM-TRANID        '
           DISPLAY '@@B:20:W18'
                 MOVE MOCK-ALPHA-STATUS TO CDEMO-FROM-TRANID
               WHEN 'CDEMO-FROM-PROGRAM       '
           DISPLAY '@@B:20:W19'
                 MOVE MOCK-ALPHA-STATUS TO CDEMO-FROM-PROGRAM
               WHEN 'CDEMO-PGM-CONTEXT        '
           DISPLAY '@@B:20:W20'
                 MOVE MOCK-ALPHA-STATUS TO CDEMO-PGM-CONTEXT
             END-EVALUATE
             GO TO SPECTER-READ-INIT-VARS
           ELSE
           DISPLAY '@@B:19:F'
           END-IF.
           MOVE MOCK-RECORD TO MOCK-PENDING-RECORD
           MOVE 'Y' TO MOCK-PENDING-FLAG.
       SPECTER-INIT-DONE.
           CONTINUE.

      * SPECTER: read the next mock record, honoring pending payload data
       SPECTER-NEXT-MOCK-RECORD.
           IF MOCK-PENDING-FLAG = 'Y'
           DISPLAY '@@B:21:T'
             MOVE MOCK-PENDING-RECORD TO MOCK-RECORD
             MOVE 'N' TO MOCK-PENDING-FLAG
             MOVE 'N' TO MOCK-EOF-FLAG
           ELSE
           DISPLAY '@@B:21:F'
             MOVE 'N' TO MOCK-EOF-FLAG
             READ MOCK-FILE INTO MOCK-RECORD
              AT END
                MOVE 'Y' TO MOCK-EOF-FLAG
                MOVE SPACES TO MOCK-OP-KEY
                MOVE SPACES TO MOCK-ALPHA-STATUS
                MOVE 0 TO MOCK-NUM-STATUS
             END-READ
           END-IF
      * SPECTER synthetic EOF: an `EOF:` op key acts as an
      * on-demand EOF trigger so coverage-mode tests can fire
      * `IF MOCK-EOF-FLAG = 'Y'` :T probes at any read site.
      * Stream-position-controlled by the test deck; Java
      * ignores unmatched op keys, so parity holds.
           IF MOCK-OP-KEY(1:4) = 'EOF:'
           DISPLAY '@@B:22:T'
             MOVE 'Y' TO MOCK-EOF-FLAG
             MOVE SPACES TO MOCK-OP-KEY
             MOVE SPACES TO MOCK-ALPHA-STATUS
             MOVE 0 TO MOCK-NUM-STATUS
           ELSE
           DISPLAY '@@B:22:F'
           END-IF.

      * SPECTER: apply trailing SET:<var> payload records for the current mock op
       SPECTER-APPLY-MOCK-PAYLOAD.
           PERFORM SPECTER-NEXT-MOCK-RECORD
           IF MOCK-EOF-FLAG = 'Y'
           DISPLAY '@@B:23:T'
              GO TO SPECTER-PAYLOAD-DONE
           ELSE
           DISPLAY '@@B:23:F'
           END-IF
           IF MOCK-OP-KEY(1:4) = 'SET:'
           DISPLAY '@@B:24:T'
             CONTINUE
             GO TO SPECTER-APPLY-MOCK-PAYLOAD
           ELSE
           DISPLAY '@@B:24:F'
           END-IF
           MOVE MOCK-RECORD TO MOCK-PENDING-RECORD
           MOVE 'Y' TO MOCK-PENDING-FLAG.
       SPECTER-PAYLOAD-DONE.
           CONTINUE.
